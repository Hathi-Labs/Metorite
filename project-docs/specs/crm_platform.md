# CRM — the Metorite port, two modes, and the Zoho mirror

> **Dated 2026-11-11, price (D204.9).** Seat tiers are final. The flat ₹500 seat ends when PLN-0 merges. Until then the code sells the flat seat. Read each line that says the flat seat as the seat of D152 after PLN-0. Lines: 792 and 1236.

> **Built 2026-12-02, CRM-U17b-1 (task 1318), merged in PR 3496:** the shared parts `SaveMark`, `useAction` and `failureWords`, on branch `crm-u17b1-mt-6b2c2bd8` (§20.21). No screen used them in that PR. Frontend only.
> **Built 2026-12-02, CRM-U17b-2a (task 4929), merged in PR 3511:** Access and Record names use `useAction` and `SaveMark`, on branch `crm-u17b2a-mt-5ff3692a` (§20.21). The two "saved" toasts are gone. Frontend only.
> **Built 2026-12-04, CRM-U17b-2c (task 4931), merged in PR 3628:** the lead-conversion selects, the Sync health boxes and the field studio order and Restore use `useAction` and `SaveMark`, on branch `crm-u17b2c-mt-42b5f760` (§20.21). Frontend only.
> **Built 2026-12-04, CRM-U17b-2b (task 4930), merged in PR 3603:** the controls of the pipeline settings that save on change use `useAction` and `SaveMark`, on branch `crm-u17b2b-mt-db408493` (§20.21). Frontend only.
> **Built 2026-12-02, task 4909, not merged:** Tab reaches each toggle in the Board options panel, and Escape gives the focus back to its button (§21.9). Frontend only.
> **Built 2026-12-01, CRM-UI-3 (task 3707), not merged:** each saved-view chip shows its record count, and a count that cannot be exact shows no number. Each read of the list or board on screen reads the counts again (§21.3). A related list (the address names a record) shows no chip number, because no chip is that list. Frontend only.
> **Built 2026-12-01 on branch `crm-ui4-mt-b17cb141`, not merged, task 3708 (CRM-UI-4):** "View all" on a related list opens the CRM list of the same records (§21.3).
> **Built 2026-12-01, task 4638 (follow-up of CRM-UI-1a):** the date editor says that a day counts in the CRM's time zone. A picklist filter keeps its values in option order. A ticked comma value can be removed, and its row shows the reason as text (§21.3).
> **Built 2026-11-30, task 4377:** a text filter counts each value that the answer states (§18.16.6).
> **Built 2026-11-29, task 4339:** a text filter decides a short form from every stored value, not from the 500 most frequent ones (§18.16.6).
> **Built 2026-11-29, task 4282:** a filter value keeps "+", "#" and a leading minus, and a no-break space no longer hides a record (§18.16.6).
> **Built 2026-11-29, task 4280:** a text or picklist filter of a module counts only the value that the member asked for, in every script (§18.16.6).
> **Built 2026-11-29, task 4343:** a term answer decides only the word of its question (§18.16.4).
> **Built 2026-11-18, CRM-Q34-12 (task 3761):** a module route takes the API name or the label of a module. `modules.resolve_module` is the one resolver. It tries the API name, the folded API name, then the label, plural label and singular label. It never guesses between two modules, and an unknown module answers a 404 that names up to 3 close ones. The list, record, timeline, field list, field search, term and aggregate paths use it. No flag, no new tool. Fence: `tests/unit/test_crm_module_resolver.py`.
> **Built 2026-12-22, task 3726 (not merged):** a reply that reaches its budget of CRM reads lists the parts that are left and offers to go on (§18.16.3). It is behind `CRM_MODULE_FIND_ORGS`, which the production snapshot of 2026-12-15 reads as `*`, so it goes live with the release. No migration.
> **Built 2026-11-18, CRM-Q34-6 (task 3699):** `crm_list_fields` finds a field by its words in one module or in each mirrored module. It is dark behind `CRM_MODULE_FIND_ORGS`, empty by default.
> **Built 2026-11-22, task 3869 (not merged):** the mirror reads each generic module in full once in 7 days, and discovery queues one full read of a module whose stored pick-list values left the current options (§18.7, CRM-Q6a). It is dark behind `CRM_MODULE_REREAD_ORGS`, empty by default. No migration.
> **Built 2026-11-22, task 3870 (not merged, round 3 on 2026-11-28):** the weekly read of a generic module is also its delete walk (§18.7, CRM-Q6a). A row that two complete weekly reads missed goes, by the rule and the guards of the core walk. Each walk counts Zoho at its start (owner choice, 2026-11-28). Migration 525 adds `crm_module_records.ext_seen_at`. The same flag gates it. Its R8 file ran on a real database on 2026-11-28: 7 passed, 0 skipped.
> **Built 2026-12-22, task 4254 (not merged):** a delete walk asks Zoho about each record that two walks missed, before it deletes the row (§18.7, "The check before a delete"). So a record in an approval process stays. The 24-hour gap between two strikes now runs from the end of the last passing walk. The change only removes deletes. It has no new flag and no migration, so it is live for the core walk of each org when it merges.
> **Built 2026-12-23, task 6467 (not merged):** the 20 % guard of a delete walk counts only the records that Zoho confirms gone (§18.7, "The 20 % guard and the check"). So records in an approval process no longer block the delete of a record that is gone. A generic walk with no credit left for the check waits for at most 3 runs, and not for a week. It has no new flag and no migration, so it is live when it ships.
> **Built 2026-11-22, CRM-Q30c (task 3868), not merged:** the read tools say how old the Zoho mirror of a module is. `GET /crm/sync/mirror-age` gives the age of each module, and the note of the read tools adds one line when the module of the call is held, not available in Zoho, or read 2 hours ago or more. It is dark behind `CRM_MIRROR_AGE_ORGS`, empty by default. No migration. See §18.11.2.

> **Board row:** WS-53 · **Created:** 2026-10-11 · **Owner directive:** 2026-10-11
> **Status:** ✅ **APPROVED 2026-10-11 — verified against code and production** at
> `origin/main` `7176fdf56` (#837). The owner approved the plan and told the
> agent to build it. D95 is decided (§16).

> **Built:** CRM-U1, the app bar and the rail of views (2026-10-11). CRM-U2, the
> dialogs on `Modal` and the `ui/` controls (2026-10-11). CRM-0, the
> kill switch, default OFF (2026-10-11). CRM-Z1, the `crm_sources` seam and the
> Zoho read adapter (2026-10-11). CRM-Z0, the Zoho facts (§5.2, §7.2) and the
> OAuth runbook `docs/ZOHO_OAUTH_SETUP.md` (2026-10-11). CRM-T1, the tenant port
> (2026-10-11). CRM-T3, narrowed (2026-10-11): the auto-lead step and the broker
> push handler bind their tenant. The Zoho sync stays off until CRM-Z5. CRM-T5,
> the access rule, the admin floor on stages and the seed when the mode becomes
> Native (migration 243, 2026-10-11). CRM-T4, the real-database tenancy suite and
> the CRM purge (2026-10-11).
> CRM-Z3, the mirror columns, `crm_field_defs` and `upsert_from_source`
> (2026-10-11, migration 244). CRM-Z2, the Zoho connection: migration 245, the
> connect routes behind `CRM_MIRROR`, and the shared token (2026-10-11). CRM-Z6,
> the mirror write guard (2026-10-11). CRM-Z4 and CRM-Z5, the Zoho sync engine:
> migration 246, `crm_sync_runs`, the import, the loop every 10 minutes, Sync
> now and the status route (2026-10-11). CRM-U5, the first-open choice, and
> CRM-Z7, narrowed (2026-10-11): the Zoho connect flow, the sync progress, the
> title bar mode and the mirror marks. CRM-L2, the promotion of `/crm` to live,
> with the per-org list `CRM_MIRROR_ORGS` (2026-10-11, owner decision in chat).
> CRM-Q1 and CRM-Q2, discovery, the source profile and the deal pipelines
> (2026-10-12, migration 247). The other slices are not built yet.
>
> **Built later:** CRM-Q3, the new layout of §18.4 (2026-10-12). CRM-Q4, field definitions in the UI (2026-10-12). CRM-Q9, the Sync health card (2026-10-12). CRM-Q8, filters and saved views (2026-10-12, migration 250). The Deals board stages fix (2026-10-12, §18.5). CRM-Q10, a reconnect never freezes the mirror (2026-10-13, §18, a production hotfix). CRM-Q15, a Zoho module that the account turned off no longer stops the sync (2026-10-15, §18, a production hotfix). CRM-Q16, hold a module and sync one module on its own (2026-10-15, §18.8, migration 269). CRM-Q17a-1, the backend of the fill rank (2026-10-16, §18.9.3, migration 274). It is dark behind `CRM_FILL_RANK_ORGS`. CRM-Q23b, a dropped activity comes back once its module record is in (2026-10-16, §18.10, no migration).
>
> **Built 2026-10-17 on `crm-batch-m2`, not merged:** CRM-Q17b (§18.9.6) and CRM-Q23c (§18.10).
>
> **Specified, not built:** CRM-Q21 and CRM-Q22, of a custom CRM that reads well, and a mapping that the admin only approves (2026-10-16, §18.9). Batch M builds the rest of CRM-Q17a to CRM-Q20 on the branch `crm-batch-m`, not merged (§18.12.1).
>
> **Built 2026-10-17, merged as #1122, dark (`crm-batch-ai`):** CRM-Q31-1 to CRM-Q31-3, the catalogue that tells the AI what each module is for, and CRM-Q20-3a, the overlay in the aggregate and the AI tools (§18.13). No migration. CRM-Q20-3b is specified, not built. CRM-Q32 absorbs CRM-Q31-4.
>
> **Built 2026-10-18, merged as #1130, dark:** CRM-Q32, the open questions (§18.14). CRM-Q32-1 to CRM-Q32-6 are built, the screens and both halves of CRM-Q32-4 too. CRM-Q32-7 is not, because it waits for WS-61. The CRM asks the admin each question that Jev could not answer with confidence. Each answer becomes a fixed fact in the mapping plan. Every app reads it through the one read seam `org facts`. No migration, and no model call of its own.
>
> **Built 2026-10-18 on `crm-q33-answer-first`, not merged, dark:** CRM-Q33, answer first and clarify over time (§18.15). A total that depends on an open question answers on the best assumption, with a note of how, and asks one question after it. Business rules, a WhatsApp answer by number, a change in the chat, and the evidence of GST and TDS. Migration 283 adds `crm_business_rules`. It ships behind `CRM_ANSWER_FIRST_ORGS`, which is empty.
>
> **Built 2026-10-19 on `crm-answer-consistency`, PR open, not merged:** §18.16, CRM answers are consistent and fast. Today's date reaches each chat run. The card of a follow-up question never holds a run. A run has a budget of CRM reads. The org's own word for a figure maps to one field each time. The chat asks first only when two fields give totals that differ by more than 5%. A text filter counts each spelling of a value. No migration, and no new flag.
>
> **Built 2026-10-18 on `crm-q32-8`, not merged:** CRM-Q32-8, the chat tells each member with CRM access what is not clear and asks before it answers. An admin answers, and each other member proposes an answer that an admin confirms (owner direction 2026-10-18, two parts). No migration. It ships behind `CRM_QUESTIONS_ORGS`. It merges after CRM-Q32-9a (#1138) and CRM-Q32-9b (#1139).
>
> **Built 2026-10-18 on `crm-q32-9b`, not merged:** CRM-Q32-9b, the picker of a sum (§18.14.10). The amount card offers "These fields add up to the amount", and the picker shows the coverage line and the warning of the sum check. "Your answers" shows a sum, with Change and "Let Metorite choose". Frontend only. No migration. CRM-Q32-8 adds the proposals of the members to the picker, each with Confirm.
>
> **Built 2026-10-19, not merged:** CRM-Q32-10, "Re-run AI analysis" on demand (§18.14.14). An admin starts the analysis of a sync run now, through the same steps and caps. The same change binds the read cache to the org of the session. No migration and no new flag.
>
> **Built 2026-10-18, merged as #1138:** CRM-Q32-9a, the backend of an amount as the sum of 2 to 5 fields (§18.14.10). No migration. The screens wait for CRM-Q32-9b, but a CRM admin of an org on `CRM_QUESTIONS_ORGS` can already store a sum through `PUT /crm/catalogue/{module}` or the answer route. Do not revert CRM-Q32-9a after that (§18.14.13).
>
> **Built later, not merged (Batch M, `crm-batch-m`):** CRM-Q17a-1b, a "still empty" check of a stale entity (2026-10-16, §18.9.6, no migration). CRM-Q17a-2, the screens of the fill rank (2026-10-16, no migration). CRM-Q18-1b, two deadlocks of the plan lock (2026-10-16, no migration). CRM-Q19, the executor and the 200-record preview (2026-10-16, no migration).
>
> **Built later:** CRM-Q18-1, the backend of one plan (2026-10-16, §18.9.6, migration 277). The versions of the Field map live in `crm_mapping_plans`, and `crm_field_rules` stays the live set.
>
> **Built later:** CRM-Q18-2, the Field map screen of the plan (2026-10-16, §18.9.6, no migration, not merged). A pick by hand goes into a draft, and one press approves it.
>
> **Built later:** CRM-Q18-3, a column that is empty opens (2026-10-16, §18.9.6, migration 280, not merged). A fixed column with a fill of 0 takes a field rule, and the rule keeps the mark `opened_empty`. It is dark behind `CRM_FILL_RANK_ORGS`.
>
> **Built later:** CRM-Q20-1, the mapping pipeline on the decide tier (2026-10-16, §18.9.6, no migration, not merged). It writes a draft with the kinds `role`, `target` and `stage`, and never a live rule. It is dark: `CRM_DECIDE_ORGS` is empty and the three `crm.map_*` modes are `off`.
>
> **Built later:** CRM-Q20-2, the suggestion, the panel, the overlay and Undo (2026-10-17, §18.9.6, no migration, not merged). An approved `role` makes the rail row of its list open the module's own list. No record moves. The CRM-Q7b proposer is removed.
>
> **Built later:** CRM-Q5, the data the mirror loses (2026-10-12). Migration 249 adds `crm_deal_contacts.ext_source`.
>
> **Built later:** CRM-Q6a, the generic record store (2026-10-12, migration 251). See §18.7.
>
> **Built later:** CRM-Q7a, the rule table and the Field map (2026-10-12, migration 253). See §18.7.
>
> **Built later:** CRM-Q7b, the proposer of field rules (2026-10-14). It adds no migration. See §18.7.
>
> **Built later:** CRM-Q25, the typed aggregate over every module and field, and its AI tool (2026-10-16). It adds no migration. See §18.11.
>
> **Built later:** CRM-Q26, labels on CRM notes on the decide tier, dark
> (2026-10-16, migration 278). See §18.11.
>
> **Built later, merged (`5a760b10b`):** CRM-Q25e, large reads (2026-11-13,
> branch `mt-51634ef0-crm-large-reads`, no migration). Parts 1 to 4 are live.
> The long read of part 5 is dark behind `CRM_LONG_READ_ORGS`. See §18.11.
>
> **Built later, merged (#1111, `d72f92184`):** Batch I, from the branch
> `crm-batch-i` (2026-10-16, a fix round on 2026-10-17). CRM-Q24, a short read and the
> lost activities on Sync health (§18.10, no migration). CRM-Q25b, one
> time zone for each month and each date range (§18.11, no migration).
> CRM-Q25c, a NUL byte answers 422 (§18.11, no migration). CRM-Q27, the
> search of note text by meaning, dark (§18.11, migration 279).
>
> **Built later, merged (Batch I2, #1116, `413ebb1c8`):** CRM-Q28, CRM-Q29,
> CRM-Q30 and CRM-Q30b were built on 2026-10-17 in the batch branch
> `crm-batch-i2`. None is on. CRM-Q28, the
> weekly digest on `tier-powerful`, dark behind `CRM_DIGEST_ORGS` (branch
> `crm-q28-digest`, migration 281). CRM-Q29, the number check of each CRM
> answer, with two fix rounds, dark (`CRM_ANSWER_CHECK` is `off`, branch
> `crm-answer-check`, no migration). CRM-Q29 fix round 3 is merged as #1120.
> Fix rounds 4 to 7 are merged as #1133. Fix round 8, a note that explains, asks one question or says how, is built 2026-10-20 on `crm-check-explain`, PR open, not merged. CRM-Q30, a founder question set for CRM
> insights, and CRM-Q30b, the read tools say when Zoho holds more (branch
> `crm-founder-evals`, no migration). See §18.11.
>
> **Built from §19:** CRM-X4, the record page v2 (2026-10-12, §19.8).
>
> **Built from §20:** CRM-C2, one board (2026-10-13, §20.5). CRM-C3, stages
> and statuses you can shape, in both modes (2026-10-13, migration 257).
> CRM-C4a, the backend of the field studio, dark behind
> `CRM_FIELD_STUDIO_ORGS` (2026-10-13, migration 260, §20.7). CRM-C4p, the
> shared client of the field studio: the layout read, `FieldInput` and the
> client check (2026-10-14, §20.7). It draws no surface and adds no flag.
> CRM-C4b, the record UI of the field studio: the create form, the Fields
> tab, the Columns control and the filter bar read the layout when `studio`
> is on (2026-10-14, §20.7). No migration and no flag.
> CRM-C4c, the studio UI in the `fields` settings section, for an admin of a
> Native org with the flag on (2026-10-14, §20.7). It adds no migration and no
> flag.
> CRM-C6a, the Native lead-conversion mapping in the `field-mapping` section,
> dark behind `CRM_FIELD_STUDIO_ORGS` (2026-10-14, migration 261, §20.9).

> **Fixed in §20.6 (task #1096):** the Zoho Mirror sync names each stage and
> lead status by its Zoho label. An org with the split rows heals on its next
> picklist read. A chain of labels queues one full read of the records.
> Built 2026-10-30 on `crm-stage-labels-mt-c6ae3dc2`, not merged. No
> migration and no flag. Fence:
> `tests/unit/test_crm_stage_labels_r8.py`.

> **Built from §3.4 (CRM-Z10):** CRM-Z10g, the names of the core records in
> a Native CRM (D133.1). Built 2026-10-28 on `crm-z10g-labels`, not merged.
> Migration 311 adds `crm_settings.labels`, `cutover_at` and `cutover_by`.
> CRM-Z10b writes the two stamps. The CRM-Z10g row of the §3.4 slice table
> holds the status too. Fence: `tests/unit/test_crm_labels_r8.py`.

> **Built from §3.4 (CRM-Z10):** CRM-Z10b, the switch from the Zoho mirror to
> Native mode, which keeps every record. Built 2026-10-28 on
> `crm-z10b-switch`, repaired twice on 2026-10-29 after the reviews, not
> merged. It is dark behind `CRM_CUTOVER_ORGS`, which ships empty. It adds no
> migration.

> Its label is "Switch to Metorite, keep the Zoho records", and the CRM-X0
> action is now "Switch to Metorite, start empty" (D133, amended 2026-10-29).
> The CRM-Z10b row of the §3.4 slice table holds the status, and §3.4.1 and
> §3.4.2 hold the watermark and the fold.
> Fences: `tests/unit/test_crm_cutover_switch_r8.py` and
> `app/crm/lib/cutoverSwitch.test.ts`.

> `PUT /crm/settings/labels` is admin only, and Mirror mode gets 409.
> `GET /crm/mode` serves the stored names in Native mode with no flag. Each
> member reads them, also with no client mode. The start over and "Change CRM
> setup" each clear the names and the two stamps. The admin renames the record
> types in Fields, "Record names". A list name alone is enough.

> **Built: CRM-Q34-1 and CRM-Q34-2 (tasks 3693 and 3694, 2026-11-17).** A
> number range and a lookup by the id of a core record answer. The refusals
> of a module total name a step that works. Built on
> `crm-rung0-mt-c18dfcf9`, not merged. No migration and no flag. §18.17 holds
> the slices and their status.

> **Built dark: CRM-Q34-7 (task 3700, 2026-11-17).** `q` on a module list and
> a module total finds across the module, behind `CRM_MODULE_FIND_ORGS`
> (empty). Built on `crm-q34-7-mt-66a5c0f2`, not merged. No migration.
> §18.17.2 holds the slice.

> **Built dark, not merged: CRM-Q34-8 (task 3702, 2026-12-22).** A business rule can
> name one field, and the chat shows the rule in the field list, the total and
> the refusal of that field. It is behind `CRM_RULE_FIELDS_ORGS` (empty), with
> one migration. §18.17.3 holds the slice.

> **Supersedes for new work:** `crm_app.md` (WS-26). That file stays the as-built
> record of the CRM that exists. It keeps the data model (§3), the API (§4) and
> the sync design (§7.1) that this plan reuses. Do not re-derive them here.


---

## 0. The answer in one paragraph

The CRM already exists, and most of it works. WS-26 built the `crm_*` tables,
a 8,889-line gateway package, the `/crm` app, a CRM agent and a two-way Zoho
sync. Three things stop it from being a Metorite app:

1. Three of its tables are not tenant-isolated, so a member of any organization can read every contact, deal and activity.
2. Its Zoho link is one global credential in `.env`, so only one company can connect.
3. Its UI is older than the house look.

This plan fixes those three in that order. Then it adds the new product shape.
Each organization picks **Native** (Metorite is the CRM) or **Mirror**
(Metorite copies an external CRM, Zoho first).

---

## 1. Scope and non-goals

### 1.1 What the owner asked for (2026-10-11)

1. Port the CRM from the Command Center era into Metorite, with its database.
2. Find what is missing, and bring the UI up to the other Metorite apps.
3. Support two modes. **Native** is a standalone CRM. **Mirror** copies the
   data of an external CRM, runs insights on it, and syncs on a schedule.
4. Mirror Zoho CRM first. Add the other popular CRMs later.

### 1.2 In scope

- The tenant port of every `crm_*` table and every CRM code path (§4).
- One connector seam for external CRMs, and the Zoho adapter on it (§5).
- The parts a Native CRM still lacks (§6).
- The joins to Projects, My Tasks, Calendar, Email, WhatsApp, People and chat (§7).
- The UI uplift to the one look (§8), and insights (§9).
- The shell manifest (§11) and the path from `preview` to `live` (§13).

### 1.3 Non-goals

- **A second CRM spec for the same tables.** This file owns new work. The
  as-built record stays in `crm_app.md`.
- **Two-way sync in Mirror v1.** Mirror v1 reads only (§3.2, D95.3). Write-back
  is a later, opt-in slice (CRM-Z9).
- **A provider other than Zoho in this plan.** §5.1 defines the seam that the
  next provider uses. Each new provider gets its own slice list when the owner
  picks it (Q5).
- **Marketing automation, sequences, telephony and invoicing.** These stay out,
  as `crm_app.md` §1 already says.
- **Products, price books and proposals.** D22 puts them in CRM scope. They
  need their own section before any ticket exists (CRM-S9 is a spec slice only).

---

## 2. Measured state (2026-10-11)

### 2.1 What exists and works

| Part | Where | State |
|---|---|---|
| Schema | `infra/postgres/144_crm.sql`, `145_crm_zoho_sync.sql`, `163_crm_auto_lead_cursor.sql`, `169_crm_stage_discipline.sql` | 13 tables, applied on prod |
| API | `apps/services/gateway/gateway/routes/crm/` (13 files) | Behind `require_feature_router("crm")` |
| Records | `records.py` | CRUD for leads, deals, contacts and organizations |
| Pipeline | `pipeline.py` | Board, stage moves with entry rules, lead conversion |
| Timeline | `activities.py` | Notes, tasks, status changes, and the caller's email threads |
| Reports | `reports.py` | Forecast, funnel, win and loss, owner leaderboard |
| Export | `export.py`, `gateway/csv_export.py` | CSV, complete or refused |
| Settings | `admin.py` | Stages and lost reasons |
| Zoho import | `import_zoho.py`, `stage_metadata.py` | Backfill and stage repair |
| Zoho sync | `sync_zoho.py`, `ingestion/sources/zoho/{client,writer}.py` | Two-way, 600 s loop, `CRM_ZOHO_SYNC` |
| Auto-lead | `auto_lead.py` | Unknown inbound sender becomes a lead. `CRM_AUTO_LEAD` is OFF |
| Agent | `apps/agents/agent-crm/` | 4 read tools, 4 write tools that ask first |
| UI | `workbench/control_plane/src/app/crm/` | 7 tabs, kanban, record sheet, reports, settings |
| Chat card | `src/components/crm/CrmEvidence.tsx` | Renders the read tools |

### 2.2 Production, measured 2026-10-11

- **The CRM tables are empty.** Each entity table holds 0 rows.
  `crm_deal_statuses` holds the 6 seed rows. `crm_sync_cursors` holds 0 rows,
  so no Zoho cycle has completed against this database.
- The 2026-08-06 backfill (737 organizations, 551 deals) was on the old box.
  It did not move to Supabase. **No customer data needs a migration.**
- **9 organizations exist**, and 8 of them are not Fracktal. Their members
  hold `feature:*`, so they hold `feature:crm` (migration 207).
- **10 of the 13 `crm_*` tables are tenant-scoped on prod.** The generated
  phases gave them `organization_id NOT NULL` and FORCE RLS on 2026-08-23.
  `crm_contacts`, `crm_deals` and `crm_activities` have no tenant column, no
  policy and no FORCE RLS.
- **The seed rows belong to the org `default`.** That is 6 deal stages, 5
  lead stages and 6 lost reasons. So under RLS, `fracktalworks` and every
  other org see no stages today.
- **On the box, `CRM_ZOHO_SYNC=false`**, and the box `.env` holds no Zoho
  refresh token. The old sync loop does not run.
- `/crm` is `preview` (`launch_surface.md` §2). The nav hides it. The routes
  answer.

### 2.3 Defects

Each one is real at `7176fdf56`. The last column names the slice that fixes it.

| Id | Defect | Evidence | Slice |
|---|---|---|---|
| **CR-1** | 🔴 **Any member of any organization reads and writes the shared contacts, deals and activities.** These 3 tables have no tenant column, so `tenant_session()` filters nothing. The other 10 tables are scoped on prod. The data is empty today. The first contact, deal or activity that any org writes is visible to all 9. | `144_crm.sql`, `core.py:44-68`, `207_every_app_by_default.sql:85-112` | CRM-0, then CRM-T1 |
| **CR-2** | **The tenant column name is taken.** `crm_contacts`, `crm_deals` and `crm_activities` hold `organization_id`, but it points at `crm_organizations`, the customer company. | `scripts/gen_tenant_migration.py:138-141`, `144_crm.sql:74,197,289` | CRM-T1 |
| **CR-3** | **Unique keys are global, not per tenant.** `zoho_id UNIQUE` on 5 tables, status `name UNIQUE`, lost reason `label UNIQUE`, and `crm_sync_cursors` keyed on `module` alone. A second org collides on its first import. | `144_crm.sql:49,80,108,118,133,177,223,293`, `145_crm_zoho_sync.sql:149-158` | CRM-T1 |
| **CR-4** | **Three background paths open an unbound session.** The sync loop, the auto-lead hook and the broker push handler use `_get_db()`. Under FORCE RLS they see zero rows. Today they see every org. | `sync_zoho.py:1152-1163`, `auto_lead.py:279-284,656-690`, `broker_handlers.py:191-200`, HANDOFF H-201 | CRM-T3 |
| **CR-5** | **The Zoho token is one global value in `.env`.** `_persist_tokens` writes `ZOHO_REFRESH_TOKEN` to the box file. The client caches the access token in `.zoho_token_cache.json` in the working directory. | `routes/oauth.py:62-70,226-260`, `ingestion/sources/zoho/client.py:17-75` | CRM-Z2 |
| **CR-6** | **Per-org keys leak into a process global.** `configure_integrations` copies `provider_keys` into `os.environ`, for every integration and not only Zoho. CRM-Z1 does not touch it, because the adapter takes its credential as an argument. | `acb_llm/key_store.py:416-530`, `routes/integrations.py:55-80` | CRM-Z11 for Zoho. The other integrations need their own item |
| **CR-7** | **The Zoho data centre is one operator setting.** `ZOHO_API_DOMAIN` and `ZOHO_ACCOUNTS_URL` default to `.com`. Only `acb_skills/integrations.py:78` reads `ZOHO_REGION`, and the client does not. | `routes/integrations.py:106-123,430-470` | CRM-Z1 |
| **CR-8** | **No rate-limit handling.** Neither the client nor the writer handles a 429 or Zoho's `TOO_MANY_REQUESTS`. | `ingestion/sources/zoho/client.py`, `writer.py` | CRM-Z1 |
| **CR-9** | **One sync for the whole process.** `_cycle_lock` is a process-global `asyncio.Lock`, and the loop syncs one Zoho tenant. | `sync_zoho.py:1116` | CRM-Z5 |
| **CR-10** | **Any member edits the stages and lost reasons.** `admin.py` checks `feature:crm` only. | `admin.py:278-425` | CRM-T5 |
| **CR-11** | **A second task store.** CRM follow-ups are `crm_activities type='task'`. D52 and D53 say `pm_tasks` holds every task in the product. | `144_crm.sql:276-301`, `crm_app.md` §6 | CRM-S1 |
| **CR-12** | **The UI breaks the house rules.** No `AppTopBar`, 6 hand-rolled overlays, raw `<select>`, a third colour map (`board.ts:60-87`), no read cache, no `EmptyState`, no shell manifest. | The old header (`page.tsx` at `ba25a686c`, lines 199-293, closed by CRM-U1), H-148, `sharedTaskUi.test.ts:467-479` | CRM-U1 to U6 |
| **CR-13** | **The kanban has its own drop logic.** It uses HTML5 drag events and not `lib/boardDrop.ts`. | `KanbanBoard.tsx:74,185` | CRM-U3 |
| **CR-14** | **Offboarding skips the CRM.** An org purge leaves its CRM rows. | `acb_auth/offboard.py:17-26,67-73,134` | CRM-T4 |
| **CR-15** | **No test runs CRM SQL against a real database (R8).** All 14 CRM suites use `_crm_fakes.py`. | `tests/unit/test_crm_*.py` | CRM-T4 |
| **CR-16** | **Only one pipeline.** `stage_metadata.py` stops when Zoho has more than one. A real Zoho org often has two or more. | `stage_metadata.py`, D-CRM-11 | CRM-S7 |
| **CR-17** | **No custom fields.** Fields live in migrations. A Zoho org has many custom fields, and a mirror without them loses data. | `crm_app.md` §1 non-goals | CRM-Z3 |

---

## 3. The two modes

### 3.1 What a mode is

A **mode** is a property of the organization, not of a member. It lives in
one row of a new `crm_settings` table, keyed on `organization_id`.

| Mode | Who owns the records | What Metorite does |
|---|---|---|
| **Native** | Metorite | Every CRM feature, read and write |
| **Mirror** | The external CRM | Copy, show, search, report, and give insights. No write to a mirrored field |

A new organization starts with **no mode**. The first open of `/crm` shows a
choice of two cards: "Use Metorite as your CRM" and "Connect your CRM". This
follows the one-click rule (memory: customer setup is one click).

### 3.2 Mirror v1 reads only

D95.3 decides this. The reasons:

1. **The customer's CRM is their system of record.** Root `AGENTS.md`
   constraint 8 holds. A read-only mirror cannot corrupt it.
2. **The consent screen asks for less.** Read scopes are an easier "yes" for
   a customer admin than full write scopes.
3. **D52.5 named five costs of a connector.** They are a token, a webhook
   receiver, a poll scheduler, a rate limiter and a three-way merge. A
   read-only mirror needs the first four and not the merge.
4. **The write path exists.** WS-26b built it. CRM-Z9 can turn it on for one
   org later, behind its own flag.

### 3.3 What a member can do in Mirror mode

- Read every mirrored record, with its custom fields.
- Filter, sort, save views, export and search.
- See reports and insights, and ask the CRM assistant.
- Add **Metorite-only** items to a mirrored record: a task in the one task
  store, a note, or a logged call. A badge marks each one as "Only in
  Metorite". CRM-Z9 can push them upstream later.
- Open the record in the external CRM through a deep link.

A member cannot edit a mirrored field. The gateway refuses it with a 409 that
names the source system. The UI shows the field as locked. The gateway is the
boundary, and the UI is a courtesy.

### 3.4 Moving between modes

| From | To | Allowed | How |
|---|---|---|---|
| no mode | Native or Mirror | Yes | The setup choice |
| Mirror | Native | Yes | Two switches, and each name says what happens to the records (D133, amended 2026-10-29). "Switch to Metorite, keep the Zoho records" (CRM-Z10b): a final sync, then the mode flips, every record stays, and the connection closes. This is WS-26e's cutover, made a per-org action (CRM-Z10). "Switch to Metorite, start empty" (CRM-X0): every record goes, after a download offer and a typed `DELETE`, and an empty Native CRM opens |
| Native | Mirror | Only while the org has 0 native records | A mirror over native data is a merge, and v1 has no merge |
| Native or Mirror | no mode | Yes, with 0 records and no live connection | Change CRM setup (CRM-U5b) |

**The cutover, measured in the code on 2026-10-27 (owner ask: leave Zoho and keep every record).** Mirror to Native was not built then. *Corrected 2026-10-28: CRM-Z10b builds it, through `POST /crm/cutover` (the row below).* Before CRM-Z10b, an org that synced from Zoho had three paths, and none kept its data writable:

1. **Disconnect** keeps the records read only, and the org stays in Mirror mode (`routes/crm/connection.py`, `disconnect_zoho`).
2. **Start over** (`POST /crm/reset`) deletes the records.
3. **No mode change** exists from Mirror to Native in `PATCH /crm/settings`. `ALLOWED_MODE_CHANGES` (`routes/crm/settings.py`) holds three pairs: `(None, "native")`, and `("native", None)` and `("mirror", None)` of CRM-U5b. CRM-Z10b adds no `("mirror", "native")` pair, so the PATCH still refuses that change with 422. Fence: `test_crm_upsert_from_source_fence.py::test_the_mode_change_list_has_no_mirror_to_native`.

A flip of the mode alone would also lose four things:

- **Custom modules.** A Native org gets an empty module list (`routes/crm/modules.py:17`), and a generic record has no native writer (`app/crm/lib/modules.ts:14`).
- **Editable imported records.** The UI locks a field and a card drag on `ext_source`, in every mode.
- **Settings.** Zoho owns the fields, stages, lost reasons and the conversion mapping in Mirror mode.
- **Attachments.** The mirror syncs none.

The slices, in Metorite under sub-epic CRM-Z10 of epic #477:

| Slice | What | Fence |
|---|---|---|
| CRM-Z10a | ✅ Built 2026-10-28 on `crm-z10-cutover`, not merged, dark (`gateway/routes/crm/cutover.py`, `app/crm/components/CutoverCard.tsx`, `tests/unit/test_crm_cutover_preview_r8.py`). The preview, with no write. Admin only, Mirror mode only (409 `not_mirror` otherwise). Counts in Zoho come from the last good sync run, shown "as of <time>". It makes no live Zoho call in v1. Counts in Metorite cover each table, with Zoho rows and native rows apart. It lists what does not move (attachments), each Zoho owner with no Metorite member and the number of records of each, the labels that stay, each module that is held, unavailable or incomplete, and the last good sync | R8: a hash of each `crm_*` table and of `integration_connections` is equal before and after the call, and a fake source records 0 calls |
| CRM-Z10c | The lock follows the mode, not `ext_source`. `isLocked(record, mode)` in `lib/connect.ts` locks only in Mirror mode, and while the mode is not known. In Native mode an imported record shows "Imported from Zoho on <date>", where the date is the `created_at` of its local row. `pipelines.py` `_native_pipeline` reads the mode only | vitest: editable in Native, locked in Mirror, locked while the mode is not known. A test: a PATCH of a Zoho pipeline gives 200 in Native and 409 in Mirror |
| CRM-Z10d | Custom modules stay visible in Native mode and become editable. `PATCH /crm/modules/{module}/records/{id}` takes `name`, `owner_email` and `fields`, and it checks each key against `crm_field_defs` of `module:<ApiName>`. `crm_module_records` joins `MIRROR_RECORD_TABLES`. `mirrored_modules()` returns the profile modules in Native mode when the org holds module records, and the AI catalogue lists them. No create, delete or field-def edit in v1. **Status 2026-10-28:** the gateway is merged (#1422). The sheet (`ModuleRecordSheet`) edits the name, the owner and each field in Native mode, and it stays read only in Mirror mode | R8: a Mirror PATCH gives 409, a Native PATCH gives 200, and the counts match after a cutover |
| CRM-Z10e | Attachments. Not a gate for the switch (owner, 2026-10-28, D133). The preview says that they stay in Zoho. Later: Z10e-1 picks the scope, the table and the storage. Z10e-2 adds `list_attachments` and `download_attachment` to the `CrmSource` seam, with the scope in `ZOHO_READ_SCOPES`, and each org reconnects once. Z10e-3 adds a tenant table `crm_attachments` to `RESET_TABLES` and the purge tests | Count and `sum(size_bytes)` equal Zoho's, and each `sha256` matches |
| CRM-Z10g | ✅ Built 2026-10-28 on `crm-z10g-labels`, not merged (migration 311, `gateway/routes/crm/settings.py`, `app/crm/components/RecordNamesCard.tsx`, `tests/unit/test_crm_labels_r8.py`). The migration also adds `cutover_at` and `cutover_by` for CRM-Z10b. Native labels (D133.1). `crm_settings.labels` JSONB NULL (migration, expand only). `GET /crm/mode` serves it in Native mode, with no `CRM_FILL_RANK_ORGS` gate. An admin rename route and control | R8: a renamed label shows in `GET /crm/mode` and survives a restart |
| CRM-Z10b | ✅ Built 2026-10-28 on `crm-z10b-switch`, repaired 2026-10-29 after the review (one P0, one P1, two P2), not merged, dark behind `CRM_CUTOVER_ORGS` (default empty, the grammar of `CRM_ORGS`, and it needs `CRM_MIRROR_ORGS` too). The button and the dialog title are "Switch to Metorite, keep the Zoho records" (D133, amended 2026-10-29). *Owner, 2026-10-29:* production sets `CRM_CUTOVER_ORGS=*` once this slice passes its staging test, and each org's admin presses the switch. The default in the code stays empty. Files: `gateway/routes/crm/cutover.py`, `app/crm/components/CutoverDialog.tsx`, `app/crm/lib/cutoverSwitch.ts`. *Corrected 2026-10-28:* it adds NO migration, because migration 311 of CRM-Z10g holds `labels`, `cutover_at` and `cutover_by`. The switch has three phases. (1) `POST /crm/cutover/start` checks the mode, the Zoho token (409 `needs_reconnect`), the open import and each module. Then it runs the final sync through the normal engine, each page in its own transaction. It starts no label, vector, mapping, question or digest step. *Corrected 2026-10-29 (review P0):* it always starts its own full run and returns its `run_id`. A good run that is fresh is no shortcut, because a "Sync it on its own" run reads one module, and its row looks the same. `GET /crm/cutover/status` reports the run. (2) `POST /crm/cutover` runs ONE transaction. It takes the advisory connect lock FIRST, then `crm_settings` `FOR UPDATE`, in the order of the start over. It checks the mode, no open run, and that the newest run IS the run of phase 1 (the `run_id` of the body), ended well in the last 15 minutes by the database clock. Any other newest run, a scheduled run that ended after the final run too, is 409 `final_sync_missing`, and nothing changes. A Native org with a cutover stamp skips these checks, so a retry needs no `run_id`. Then it checks each module again. Then it folds the overlay in the Mirror board order (§3.4.2), copies the names of the newest source profile to `crm_settings.labels`, sets `source = 'metorite'` on `crm_field_defs`, rewinds the watermark (§3.4.1), and sets `mode = 'native'`, `cutover_at`, `cutover_by` and no `connection_id`. One audit line, `crm.cutover`, after the commit. (3) After the commit, `connection.disconnect_zoho_reporting` revokes the token and deletes the credential. *Corrected 2026-10-29 (F2):* it holds the connect lock from its status read to its UPDATE, so two calls at one time revoke once and write one audit line. *Corrected:* the old `disconnect_zoho` never fails on a revoke, so the answer now says what Zoho said: `confirmed`, `not_confirmed` or `not_configured`. With `not_confirmed`, the customer removes Metorite from the connected apps in Zoho. A failure of phase 3 leaves a Native org with a live token, and "Finish closing Zoho" runs it again. *Corrected 2026-10-29:* that button reads the status first and posts only when it says `done` (F6). The card reads the status only when `GET /crm/mode` says `cutover_done` (F3). After a lost answer, a second press of the dialog sees `not_mirror`, reads `done` and sends the switch again (review P2). A 409 `module_incomplete` adds its modules to the "Leave out" step (review P2). *Corrected 2026-10-29, round 2:* phase 2 also needs the final run to have READ each key (reason `not_read`, review P1). A run that reaches `MODULES_RESERVE` ends `ok` with no key for a generic module, so such an imported module is `not_read`. A one-module run names its keys in `counts["run_only"]` (no migration), and each other imported key is `not_read` (verifier P3-1). Leave out still overrides it. Only phase 2 applies the rule. One revoke takes 35 s at most (`REVOKE_TIMEOUT_SECONDS`). The dialog keeps the run of a slow sync for the next press. A card that throws draws the start-empty switch in its place. *Corrected 2026-10-30, round 3:* phase 1 starts the final sync with `engine.acquire(final=True)`. That run reads each generic module now, also one that a run read less than `MODULE_READ_EVERY` (an hour) ago. An offset-paged module has no cursor to move, so the final run reads it in full. So the final run costs about one full read of each such module, once. The reserve still applies, and a reserve hit still leaves the key out, so `not_read` catches it. The row carries `counts["run_final"]`, and phase 2 refuses a run without it (409 `final_sync_missing`). The `run_only` rule stays as a second fence. A module with a finished import can wait for its fields again: a reconnect lost its scope for a while, then discovery ran short of credits. The run then counts it `skipped` and reads no record, so phase 2 finds it `not_read` too. *Corrected 2026-10-30, round 4:* the proof of a read is its end in this run, never a key in `counts`. Every core key is always in `counts`, and an import-kind run inherits the module keys of an older import. Each read writes `checked_at` at its end, for every entity, and the final run notes `planned_ms` in `counts["run_final"]`. Phase 2 finds a key `not_read` when no read of it ended after that time. The final run also walks each offset-paged core entity now (the 24 h walk), and a stopped read by offset starts again from page 1. Phase 2 refuses with a `deal_contacts` row (`roles_waiting`, with the number of deals) while deals still wait for their contacts from Zoho. Leave out overrides it, and such a deal then keeps no linked contacts from Zoho. Phase 1 takes that tick. The final run may skip a deleted list that a run read less than `DELETED_EVERY` (an hour) ago. D133 keeps a record that Zoho deletes later, so this gap is accepted. The dialog keeps the final run after a 409 that names modules, and the next press switches with it while phase 2 still takes it. *Corrected 2026-10-30, round 5:* the final run has its own budget: one day's share of the edition, once in 24 hours, less what earlier final runs spent. The scheduled runs can spend the whole daily budget, so without it an org at the floor could never switch. `CREDITS_FLOOR` still stops it on what Zoho reports, so it never drains the Zoho account. Phase 1 passes the Leave out ticks to the engine, and the final run treats those keys as held, so it neither reads nor walks them. For a left-out parent (company, contact, lead or deal), the final run marks its cursor `held_skipped`. If the switch then fails, the next scheduled sync reads each dependent entity in full once, which repairs the links. The `deal_contacts` count is the queue only. *Corrected 2026-10-30, round 6:* the delete check of a walk counts `refused` for four causes, and they count apart. Two of them mean that the read is not complete: `empty_walk` (the walk read no record while rows exist here) and `short_walk` (it read fewer records than Zoho counts). The engine flags `walk_short`, and phase 2 waits ("Zoho sent fewer records than it holds, so Metorite cannot confirm it read them all"). Two of them follow a complete read: `count_unknown` with records read, and `large_delete`. They only kept rows that Zoho may have deleted, which D133 accepts. The engine flags `delete_kept`, and nothing waits. The run log keeps `crm.sync.reconcile_refused`, and the preview keeps the `refused` number. Phase 1 passes the final run only the ticks of keys that it finds not complete. A second audit line, `crm.cutover.disconnect`. A module is not complete when it is held, unavailable, still importing, has records to retry, reads short, or the run counted `failed` for it. *Corrected 2026-10-30, round 6:* a walk that read fewer records than Zoho holds also waits (reason `walk_short`, see below). *Corrected:* one function, `cutover.module_state`, decides it for the preview and the switch. The admin may tick any such module in "Leave out", a core module too. The write guard, the overlay routes and the auto-lead step read the mode `FOR SHARE`, so a write that read `mirror` finishes before the fold. A second call answers `already_done`. The admin types `SWITCH`. It never calls `seed_native_pipeline`. The records, the pipelines and their stages, the lost reasons, `ext_source`, `ext_id` and the sync history stay | R8 (`tests/unit/test_crm_cutover_switch_r8.py`, items 1 to 21 of the audit): the counts and each `(ext_source, ext_id)` are equal before and after. The mode is `native`, `connection_id` is NULL, the switch stores the names, and Zoho saw one revoke. The fold keeps the board of the five fixture cases. The watermark rewinds, also during a cycle that holds the mode. A second call changes nothing. An open run, a stale final run and each refusal write nothing. A failure rolls back all of phase 2. A run that raced the commit stops with `mode_changed`. Two calls at one time switch once. A one-module run, a commit with the id of another run, and a run that ended after the final run are each 409 `final_sync_missing` and write nothing. Two closes of Zoho at one time revoke once. vitest (`cutoverSwitch.test.ts`): the Mirror board of each case equals its Native board, column and hue. The run id goes to phase 2, a lost answer finishes on the second press, and "Finish closing Zoho" posts only after the switch. vitest (`components/crmZ10b.test.ts`): the two labels are unique, and both choices show once each with `can_switch`. Round 2: a run that hit the reserve and a one-module run are each 409 `module_incomplete` (`not_read`) and write nothing, on the real engine. A slow revoke stops at the limit (`test_crm_connection.py`). A kept run is read before a new start, and a card that throws keeps start empty on the screen. Round 3: a module read 10 minutes before the final run, then edited in Zoho, is read by the final run, and the edit is in Metorite after the switch. A scheduled run with its own id is 409 `final_sync_missing` and writes nothing. A module that waits for its fields is `not_read`. Round 4, on the real engine: the final run reads an offset-paged module in full, walks an offset-paged core entity, and reads a stopped read by offset from page 1. An import-kind final run with inherited module keys finds them `not_read`. Deals that wait for their contacts are 409 `module_incomplete` with a `deal_contacts` row and write nothing, and Leave out switches. Round 5: after a day whose runs spent the whole budget, the final run still completes, and the floor still stops it. A left-out offset-paged key is not walked, and the switch completes. A delete check that refuses after a complete read (`count_unknown`, `large_delete`) does not block. Round 6: an empty final walk and a short final walk each block with `walk_short` and write nothing. Phase 1 passes only the ticks of keys that are not complete |
| CRM-Z10f | ✅ Decided 2026-10-27 (D133). A cutover org keeps its source labels. The admin can rename them. It amends D95.2 for cutover orgs | Recorded in `work_plan.md` §3 |

The production runs for Fracktal and Shaurrya Tele are the owner's (CRM-Z10-run). Fracktal goes first. Shaurrya Tele goes second, because its custom modules also need CRM-Z10d (D133).

**The names of the core records, and presets (D238.6, 2026-11-29).** D238.6 amends D133.1. A new Native org may start with the names of its preset, for example Contacts as "Patients" in a clinic. The names go in `crm_settings.labels` through `PUT /crm/settings/labels`, the route of CRM-Z10g. A preset adds no store. Mirror mode keeps the names of the source, as the route already enforces. The ids, the API slugs, the door ops and the tool names stay.

The CRM screens already read the names (`GET /crm/mode`, `useSourceLabels`). The chat does not: `apps/agents/agent-crm/agents.py` holds the fixed `ENTITY_LABELS`.

| Slice | Task | What | Tier | Fence |
|---|---|---|---|---|
| PRN-1 | 4358 | The CRM chat reads the org's names through the reader of `GET /crm/mode`. The headers, the answers and the rules block of the CRM pack use them | STANDARD | A test: an org that names contacts "Patients" gets "Patients" in the search header, and an org with no names still gets "Contacts" |
| PRN-2 | 4359 | The record names card offers name sets by industry, and one function writes a set through the one route. A preset install calls the same function later | STANDARD | A vitest of the set fill, and an R8 test of one write with one change history row |
| PRN-3 | 4360 | The names reach each surface outside the CRM screens: search results, the command palette, My Day cards, notifications and Needs you rows | STANDARD | A vitest renders each surface for an org that names contacts "Patients", and finds no "Contact" text |

### 3.4.1 The watermark of auto-lead at the switch

In Mirror mode the auto-lead step stamps `processed_watermark` and makes no lead, because Zoho makes them. `T0` is the start time of the final sync. At the switch, CRM-Z10b rewinds `crm_auto_lead_cursors.processed_watermark` of each email account of the org to `T0`, when `T0` is earlier. It never goes earlier than `T0`. Mail before `T0` was the job of Zoho, and the unknown-sender check (no `crm_contacts` or `crm_leads` row holds the address) stops a duplicate lead.

*Corrected 2026-10-28, after the audit of CRM-Z10b:*

- The watermark counts `rules_processed_at`, the time the mail rules classified a message. It does not count the time that the message arrived.
- `T0` is `crm_sync_runs.started_at` of the final run.
- The rewind touches no `last_run_at` and no `activated_at`, and no cursor of another org.
- The rewind needs a lock in the auto-lead step. The step reads the mode `FOR SHARE` in the transaction of its stamp, and it reads its cursor again under that lock. So a Mirror cycle stamps before the rewind, and a later cycle reads the rewound watermark.
- Mail that Zoho turns into a lead between `T0` and the revoke can give a duplicate lead. The switch accepts it (agent default 5 below). Tell the customer to stop using Zoho first.

Fence: `test_crm_cutover_switch_r8.py`, items 7 and 8.

### 3.4.2 The fold of the overlay at the switch

*Added 2026-10-28 (CRM-Z10b). It corrects the fold of the first CRM-Z10b row.* The board must look the same after the switch as just before it. Mirror mode draws the board from the overlay (`ui_*`). Native mode draws it from `position`, `color` and `probability`, by `position`, then the name, with a retired row last.

So the switch writes those three columns in the order and the hue that Mirror drew. `cutover.fold_cutover_overlay` is the one fold, and only `cutover.py` names it.

- **Deal stages, with a saved order.** When any stage has a `ui_position`, each stage goes by its `ui_position`. Each stage with none goes after them, in the Zoho picklist order (`compareAdminOrder` in `lib/board.ts`).
- **Deal stages, with no saved order.** Each stage goes by its place in the default pipeline (`placesOf`). Each stage that the pipeline does not list follows, in the picklist order. ⚠️ A NULL `ui_position` never folds into the picklist order alone. That order is not the board (D137).
- **Lead statuses.** Each status goes by its effective position (`core.EFFECTIVE_STATUS_COLUMNS`), as the Leads board does.
- **Retired rows.** A hidden stage, and one that Zoho no longer lists, goes last, and keeps `hidden` and `source_gone_at`.
- **Colour.** The hue that Mirror drew: `ui_color`, else the stage type, else a name keyword (`keywordHue` in `statusAccent.ts`), else gray. A stored gray would paint a won lane gray in Native mode.
- **Win chance.** `probability` takes `ui_probability` when an admin set one. Then each `ui_*` value is NULL, on both tables.
- **Known limit.** Native mode has one order. A pipeline that lists its stages in another order shows the one order after the switch. The preview counts such pipelines (`pipelines_in_another_order`), and the switch does not wait for them.

Fences: `tests/fixtures/crm_cutover_board_order.json` holds five cases. The R8 suite runs them through the SQL, and `app/crm/lib/cutoverSwitch.test.ts` runs them through `orderLanes`, `toLeadLanes` and `stageAccent`.

**The agent's defaults, which the owner may change** (after D133, amended 2026-10-28):

1. The switch refuses a dead Zoho token (409 `needs_reconnect`).
2. A revoke that Zoho does not confirm still completes the switch, and the admin sees it.
3. "Leave out" also works for each of the five core modules.
4. Native mode has one global stage order.
5. The switch accepts a duplicate lead from Zoho mail between `T0` and the revoke.
6. The "Open in Zoho" links go away, because the disconnect drops the keys that build them.

**Two switches, two names (D133, amended 2026-10-29).** *Closed 2026-10-29: this was open before the production run.* The setup hub offered a CRM-X0 action with the label of the CRM-Z10b switch. The two had opposite effects (`DESIGN_SYSTEM.md` §10). The owner keeps both options, and each name now says what happens to the records:

- **"Switch to Metorite, keep the Zoho records"** is the CRM-Z10b switch. The admin types `SWITCH`.
- **"Switch to Metorite, start empty"** is the CRM-X0 action. It removes every record. The admin types `DELETE`, after the download offer.
- Each label is also the title of its dialog, and both labels live in `app/crm/lib/setup.ts`.
- With `can_switch` (the org is on `CRM_CUTOVER_ORGS`), the cutover card shows both, each once. The switch that keeps the records is the main button. The switch that starts empty has the danger tone. One line under each says what happens to the records. The hub then leaves its copy of the start-empty switch out.
- With no `can_switch` (the default), the card shows no switch. The hub shows the start-empty switch in its old place.

Fences:

- `components/crmZ10b.test.ts`: each label is unique. With `can_switch`, both choices show once each. Without it, only the start-empty switch shows.
- `components/crmX0.test.ts`: the scan of the hub's files covers the cutover files again.

Fence: an R8 test with a mail stamped before `T0` (no lead) and one after it (a lead).

### 3.5 The architecture: one store, two writers

**Both modes use one store.** The `crm_*` tables hold the records in Native
mode and in Mirror mode. There is no second schema for mirrored data, and no
cache beside the tables. The mode decides only **who may write a record
field**.

```
            Native mode                          Mirror mode
            ───────────                          ───────────
  member ─► /crm routes ─┐            Zoho ─► adapter ─► sync engine ─┐
  agent  ─► /crm routes ─┤                                            │
                         ▼                                            ▼
                 core.insert_row / core.update_row          core.upsert_from_source
                   (the write guard runs here)              (the only bypass of the guard)
                         │                                            │
                         └──────────────► crm_* tables ◄──────────────┘
                                   (organization_id + FORCE RLS)
                                               │
          ┌──────────────┬──────────────┬──────┴───────┬──────────────┬──────────────┐
          ▼              ▼              ▼              ▼              ▼              ▼
       /crm UI      crm-assistant    reports       insights       shell search    exports
```

Four rules make this hold:

1. **Every reader is blind to the mode.** The UI, the agent, the reports, the
   insights, the search provider and the export read the same tables through
   the same routes. So an AI agent reasons over Zoho data exactly as it
   reasons over native data. No reader has a Zoho branch.
2. **One write guard.** `core.insert_row` and `core.update_row` call
   `assert_writable(org, entity, fields)`. In Mirror mode it refuses a write
   to a field that came from the source, with a 409 that names the source.
   A Metorite-only item (§3.3) passes. The fence is
   `test_crm_mirror_readonly.py`.
3. **One bypass.** The sync engine writes through
   `core.upsert_from_source` only. No route, agent tool or skill imports it.
   An AST fence holds that, in the shape of the WS-26h reachability fences.
4. **The provider stays behind the adapter.** The sync engine calls the
   `CrmSource` protocol (§5.1) and never a provider client. A second provider
   adds one adapter, and the engine, the guard and every reader stay as they
   are.

**The sync engine is generic.** `sync_zoho.py` becomes `crm_sync/engine.py`.
It loops over the orgs with an active connection, binds each tenant, takes an
advisory lock for that connection, and calls the adapter. The push half that
WS-26b built stays in the engine. It runs only for a connection with
`write_back = true`, and every connection starts with `false` (D95.3).

**What the AI agents read.** `crm-assistant` reads `/crm` routes as the
member, so it sees the member's tenant and nothing else. Its read tools work
in both modes. In Mirror mode it offers no write tool for a mirrored field.
The insights of §9 run on the same rows. So a question such as "which Zoho
deals went quiet this month" needs no Zoho call. It reads the mirror.

---

## 4. The tenant port (milestone M1)

### 4.1 The rename that frees the name

`organization` means the tenant everywhere else in Metorite. In the CRM it
also means the customer company. That breaks W3 (one term for one thing), and
it blocks the tenant column (CR-2).

**D95.2 (decided 2026-10-11):**

| Today | After |
|---|---|
| table `crm_organizations` | `crm_companies` |
| column `organization_id` on `crm_contacts`, `crm_deals`, `crm_activities` | `company_id` |
| UI label "Organizations" | "Companies". *In Mirror mode, the source's own label (amended 2026-10-15, §18.9.1)* |
| tenant column | `organization_id` on every `crm_*` table, `REFERENCES organization(id)` |

"Company" is the word HubSpot uses. Zoho and Salesforce say "Account", but
`email_accounts` already holds that word in Metorite.

**How.** Use the pattern the owner approved for the `gtd_*` rename on
2026-09-21. The rename lives inside the migration that creates each table,
behind a guard, so one file answers a fresh install, an upgrade and a replay.
Index, constraint and policy names keep the old spelling.

⚠️ **Sweep the tree first, and add the guarded prologue second.** If you do it
the other way, the sweep rewrites the prologue into a no-op. The fence is the
shape of `tests/unit/test_gtd_rename_upgrade.py`.

⚠️ **R6 says "never rename in place".** The case for an exception is narrow and
measured. The tables hold 0 rows on prod, the app is `preview`, and the old
code can only fail during the restart window of one deploy. The owner accepted
this exception (Q2). CRM-0 merges first, with the switch OFF, so that window
serves no CRM traffic.

⚠️ **A changed migration file runs again on the next deploy**
(`scripts/apply_migrations.sh:281-290`). So guard each seed INSERT in
`144_crm.sql` to run only when its table has no `organization_id` column. Else
the INSERT meets NOT NULL and FORCE RLS with no tenant bound, and the deploy
stops.

### 4.2 The tenant column and RLS

One migration, at the next free number at build time (R1). Number 240 is free
on 2026-10-11. Use `223_email_accounts_unique_per_tenant.sql` as the template,
with the `$rls$` block of `238_whatsapp_bot_messages.sql:85-103`.

**It must give one result from two starting shapes.** On prod, 10 tables
already carry the column and the policy. On a fresh install, none does. So
each step is `IF NOT EXISTS` or guarded.

1. Add `organization_id UUID REFERENCES organization(id) ON DELETE CASCADE`
   to each of the 13 `crm_*` tables where it is missing. Declare the foreign
   key inline, because generated phase 3 adds `<t>_org_fk` by name.
2. Fill a NULL `organization_id` with the id of `fracktalworks` if it
   exists, else with the only org. The seed rows on prod already belong to
   `default`, and they stay there. An org gets its own seed when its mode
   becomes `native` (CRM-T5). A Mirror org gets its stages from the source.
3. Set `NOT NULL` on each table with no NULL row. *(Changed in the build,
   2026-10-11.)* With two or more orgs and no `fracktalworks`, the migration
   does not stop. That table keeps a nullable column, FORCE RLS hides its
   orphan rows, and a NOTICE names the table. Prod never reaches this, and a
   fresh install has one org. Only a shared dev database does. A stop there
   would break `scripts/dev_db.sh`. The migration looks up no `default`
   slug, because the D43-A ratchet refuses a new one.
4. `ENABLE` and `FORCE ROW LEVEL SECURITY`, with one `USING` and `WITH CHECK`
   policy on `app.tenant_id`.
5. Replace each global unique key with a per-tenant one (CR-3).
   `ON CONFLICT (zoho_id)` in `core.py:1091` changes in the same PR.
6. Remove the three tables from `HOMONYM_BLOCKED`. Regenerate
   `infra/postgres/generated/`.

### 4.3 The background paths (CR-4)

Each path binds the tenant it serves, and never the ambient one (H4).

| Path | Binds |
|---|---|
| The sync loop | Each org with an active connection, one `tenant_session(org)` per step. No session stays open across a provider call. **CRM-Z5 builds this**, because it is the engine rewrite. Until then CRM-T3 makes the old loop fail closed |
| The auto-lead hook | The tenant that the email hook already bound (`current_tenant()`), for the whole hook, also for the unknown-sender read |
| The broker push handler | The tenant that the `approve` call bound. `action_broker/broker.py:214-218` forbids a tenant taken from a proposal, a payload or a request field. RLS on `pending_actions` makes it equal to the proposal's org |

Copy `apps/services/email_ingestion/email_ingestion/scheduler.py` and its fence
`tests/unit/test_email_scheduler_tenancy.py`. CRM-Z5 replaces the process
lock with `pg_advisory_xact_lock`, keyed on the connection. Close H-201's
CRM half in CRM-T3, and point its sync bullet at CRM-Z5.

---

## 5. The connector seam and the Zoho mirror

### 5.1 One seam for every external CRM

Do not build a Zoho mirror. Build a mirror with a Zoho adapter. The next
provider then adds one adapter and no new seam.

```
gateway/crm_sources/
  base.py          # CrmSource protocol + canonical record shapes
  registry.py      # provider slug -> adapter; one list
  zoho/
    auth.py        # OAuth, data centre, refresh
    client.py      # read calls, paging, rate limits, credits
    mapping.py     # Zoho module and field -> canonical entity and field
    writer.py      # moved from ingestion/; used only by CRM-Z9
```

The protocol, in words. An adapter must:

1. Start the consent flow and finish it, and return a credential blob.
2. Refresh the blob, and report `needs_reconnect` when the refresh fails.
3. List the field definitions and the pipelines of each entity.
4. List the records changed since a cursor, one page at a time.
5. List the records deleted since a cursor.
6. List the users, so the sync can map an owner to a member by email.
7. Build the deep link to one record.
8. Report the API budget it used and what is left.
9. Revoke the credential at the provider (CRM-Z2 adds it).

**The canonical entities** are the four that exist: lead, deal, contact and
company. Plus activities (notes, calls, meetings) and users. A field that has
no canonical column goes to `custom JSONB`, described by `crm_field_defs`.

**The rule that stops a second seam (R7):** no file under `crm_sources/` reads
`settings.zoho_*`, `os.environ` or a file on disk for a credential. The
credential comes from `integration_connections` only. The fence is
`tests/unit/test_crm_sources_no_global_creds.py` (§15).

### 5.2 Zoho facts this design rests on

CRM-Z0 read each fact in Zoho's own documentation on 2026-10-11. A row that
says **measured** comes from a live probe with `curl` on the same day, with no
credential. A row that says **not confirmed** has no Zoho source yet, and it
names the slice that measures it.

- **One OAuth client serves every data centre** when it has multi-DC on. The
  consent request goes to `accounts.zoho.com`. The redirect returns `location`
  and `accounts-server`. The token request goes to that server, and the token
  response returns `api_domain`. The data centres are US, EU, IN, AU, JP, CA,
  SA and UK. ⚠️ **CN is not one of them.** The first draft named CN, and that
  was wrong (row 9).
- **The API budget belongs to the customer.** Zoho counts credits in a
  rolling 24-hour window. The cap depends on the edition and the licence
  count. For example, Professional gets 50,000 plus 500 for each licence, up
  to 3,000,000. The first draft said 10,000 and 500,000, and that was wrong
  (row 6). A normal call costs 1 credit. Past the cap Zoho answers HTTP 429.

**The facts, CRM-Z0 (2026-10-11).**

| # | Fact | Answer | Source (URL, read 2026-10-11) |
|---|---|---|---|
| 1 | The read-only scopes | The form is `ZohoCRM.<scope>.<operation>`, with a comma between scopes. **Records:** `ZohoCRM.modules.leads.READ`, `ZohoCRM.modules.contacts.READ`, `ZohoCRM.modules.accounts.READ`, `ZohoCRM.modules.deals.READ`, `ZohoCRM.modules.notes.READ`, `ZohoCRM.modules.calls.READ` and `ZohoCRM.modules.events.READ`. `ZohoCRM.modules.tasks.READ`, which CRM-Q5 now asks for. **The deleted list has no scope of its own.** The READ scope of the module covers it. **Metadata:** `ZohoCRM.settings.fields.READ`, `ZohoCRM.settings.layouts.READ`, `ZohoCRM.settings.pipeline.READ` and `ZohoCRM.settings.modules.READ`. **Users:** `ZohoCRM.users.READ`. **Org:** `ZohoCRM.org.READ`. **Bulk Read** adds `ZohoCRM.bulk.READ`. The docs write a module name in lower case, and Zoho's own MCP server writes it with a capital. **Not confirmed:** whether the case matters | [scopes](https://www.zoho.com/crm/developer/docs/api/v8/scopes.html) · [records](https://www.zoho.com/crm/developer/docs/api/v8/get-records.html) · [deleted](https://www.zoho.com/crm/developer/docs/api/v8/get-deleted-records.html) · [fields](https://www.zoho.com/crm/developer/docs/api/v8/field-meta.html) · [layouts](https://www.zoho.com/crm/developer/docs/api/v8/layouts-meta.html) · [pipelines](https://www.zoho.com/crm/developer/docs/api/v8/get-pipelines.html) · [modules](https://www.zoho.com/crm/developer/docs/api/v8/modules-api.html) · [users](https://www.zoho.com/crm/developer/docs/api/v8/get-users.html) · [org](https://www.zoho.com/crm/developer/docs/api/v8/get-org-data.html) · [bulk](https://www.zoho.com/crm/developer/docs/api/v8/bulk-read/create-job.html) |
| 2 | Paging, and the 2000-row cap | **v2:** the docs show no `page_token`. `info` holds `per_page`, `count`, `page` and `more_records`, and no `next_page_token`. The v2 docs state no 2000-row cap. **v3 and later, v8 too:** `page` reaches the first 2000 rows only. Past them a call must send `page_token`, which comes from `info.next_page_token`. `info` also gives `page_token_expiry`. A third-party report names the error `DISCRETE_PAGINATION_LIMIT_EXCEEDED`, and no Zoho page does. **The keyset read of CRM-Z1 asks for page 1 of a new window each time.** So the cap reaches only the offset fallback and a tie of more than 2000 rows | [v2 records](https://www.zoho.com/crm/developer/docs/api/v2/get-records.html) · [v3 records](https://www.zoho.com/crm/developer/docs/api/v3/get-records.html) · [v8 records](https://www.zoho.com/crm/developer/docs/api/v8/get-records.html) |
| 3 | `If-Modified-Since` and `sort_by` | The header returns "recently modified records", so it filters on the modified time. The docs show ISO 8601 with seconds and an offset, `2019-07-25T15:26:49+05:30`, on v2 and v8. So the step is one second. The adapter sends RFC 1123, and a live v2 call honoured it on 2026-08-06 with a 304 (`crm_app.md` §7.1). A 304 means "not modified since the time in the header". **`sort_by`:** v2 takes any field API name. v3 and v8 take only `id`, `Created_Time` and `Modified_Time`, and the default is `id`. **v3 and v8 make `fields` mandatory** for a list read, with 50 field API names at most | [v2 records](https://www.zoho.com/crm/developer/docs/api/v2/get-records.html) · [v8 records](https://www.zoho.com/crm/developer/docs/api/v8/get-records.html) · [status codes](https://www.zoho.com/crm/developer/docs/api/v8/status-codes.html) |
| 4 | The deleted list | `GET /crm/{version}/{module}/deleted`, the same path on v2 and v8. `type` is `all` (default), `recycle` or `permanent`. It pages by `page` and `per_page` (200 at most). The docs name no `page_token` and no sort. **Not confirmed:** the order of the rows. A row holds `id`, `display_name`, `type`, `deleted_by`, `created_by` and `deleted_time`. **Zoho keeps a recycle-bin row for 60 days and a permanent delete for 120 days.** One call costs 2 credits | [v8 deleted](https://www.zoho.com/crm/developer/docs/api/v8/get-deleted-records.html) · [v2 deleted](https://www.zoho.com/crm/developer/docs/api/v2/get-deleted-records.html) · [limits](https://www.zoho.com/crm/developer/docs/api/v8/api-limits.html) |
| 5 | Bulk Read | `POST /crm/bulk/{version}/read`. Scopes `ZohoCRM.bulk.READ` and the READ scope of the module. One job exports 200,000 rows at most. The next batch comes through `page`, or `page_token` from `next_page_token`. A page token lives 24 hours at most. The file stays for one day. It reads every module except Notes, Attachments and Emails. A query takes 25 criteria at most. The answer is not immediate: a callback or a poll says when the file is ready. To start a job costs 50 credits. **Not confirmed:** a limit on jobs at one time, and the cost of the status and download calls | [bulk limits](https://www.zoho.com/crm/developer/docs/api/v8/bulk-read/limitations.html) · [create job](https://www.zoho.com/crm/developer/docs/api/v8/bulk-read/create-job.html) · [limits](https://www.zoho.com/crm/developer/docs/api/v8/api-limits.html) |
| 6 | Credits and concurrency | **Credits per edition, rolling 24 hours:** Free 5,000. Standard 50,000 + 250 per licence, up to 100,000. Professional 50,000 + 500 per licence, up to 3,000,000. Enterprise 50,000 + 1,000 per licence, up to 5,000,000. Ultimate 50,000 + 2,000 per licence, with no cap. **A suite plan** counts as the CRM edition it holds. Zoho One Enterprise (`paid_type` `zohooneenterprise`) counts as Enterprise, through `BUNDLE_EDITIONS` in the Zoho mapping (2026-10-16, found on DEWiN). Any other suite plan keeps the 500-credit floor. **Cost:** a page of records 1, or 3 with `cvid`. The deleted list 2. Users, field and module metadata 1. A COQL query 1 to 3. A Bulk Read job 50. **Not confirmed:** whether a refused call (429) costs a credit. **Concurrency for one org and app:** Free 5, Standard 10, Professional 15, Enterprise 20, Ultimate 25. **A sub-limit of 10** covers a record read with `cvid` or `sort_by`, COQL and some writes. Past it Zoho answers `TOO_MANY_REQUESTS`. HTTP 429 means that the org spent its daily credits, or that a call passed the concurrency limit. **`X-API-CREDITS-REMAINING`** comes in the response only when half or more of the daily credits are spent | [v8 limits](https://www.zoho.com/crm/developer/docs/api/v8/api-limits.html) · [v2 limits](https://www.zoho.com/crm/developer/docs/api/v2/api-limits.html) · [status codes](https://www.zoho.com/crm/developer/docs/api/v8/status-codes.html) |
| 7 | The token endpoint | `POST {accounts-server}/oauth/v2/token`. An error comes as `{"error":"<code>"}`. **Measured:** a client id that does not exist gets HTTP 200 with `{"error":"invalid_client"}`, for the code grant and for the refresh grant. The codes are `invalid_client` (also a wrong secret for that data centre), `invalid_client_secret`, `invalid_redirect_uri` and `invalid_code`. `invalid_code` covers a code that expired or was used, and a revoked refresh token. Zoho does not document `invalid_grant`. **The throttle:** `{"error_description":"You have made too many requests continuously. Please try again after some time.","error":"Access Denied"}`, and Kaizen #43 says the status stays 200. **Limits:** 10 token requests in 10 minutes. 10 live access tokens for each refresh token, and the 11th removes the oldest. 20 live refresh tokens for each user and client, and the 21st removes the oldest. An access token lives 3600 seconds. A refresh token lives until someone revokes it. A code lives 2 minutes and works once | [token](https://www.zoho.com/accounts/protocol/oauth/web-apps/access-token.html) · [CRM tokens](https://www.zoho.com/crm/developer/docs/api/v8/access-refresh.html) · [refresh](https://www.zoho.com/crm/developer/docs/api/v8/refresh.html) · [token limits](https://www.zoho.com/accounts/protocol/oauth/token-limits.html) · [Kaizen #43](https://help.zoho.com/portal/en/community/topic/kaizen-43-tokens-and-limitations) |
| 8 | The deep link to a record | **Not confirmed by a Zoho page.** A community post gives `https://crm.zoho.<tld>/crm/<org>/tab/<Tab>/<record id>`, with `Potentials` as the tab of Deals. `<org>` is most likely `domain_name` from `GET /crm/{version}/org`, which looks like `org808232144` and needs `ZohoCRM.org.READ`. **Measured:** the web host answers at `crm.zoho.com`, `.eu`, `.in`, `.com.au`, `.jp`, `.sa`, `.uk` and at `crm.zohocloud.ca`. `crm.zoho.ca` does not resolve. So the web host is the accounts host with `accounts.` changed to `crm.`. CRM-Z6 measures the full link on Fracktal's tenant | [record link post](https://help.zoho.com/portal/en/community/topic/sending-a-link-to-a-record-in-an-email-template) · [org](https://www.zoho.com/crm/developer/docs/api/v8/get-org-data.html) |
| 9 | The data centres | `location` → accounts server → API host: `us` `accounts.zoho.com` `www.zohoapis.com`. `eu` `accounts.zoho.eu` `www.zohoapis.eu`. `in` `accounts.zoho.in` `www.zohoapis.in`. `au` `accounts.zoho.com.au` `www.zohoapis.com.au`. `jp` `accounts.zoho.jp` `www.zohoapis.jp`. `ca` `accounts.zohocloud.ca` `www.zohoapis.ca`. `sa` `accounts.zoho.sa` `www.zohoapis.sa`. `uk` `accounts.zoho.uk` `www.zohoapis.uk`. The token response gives the API host. **Measured:** `www.zohoapis.ca`, `.sa` and `.uk` answer. **CN is not on the multi-DC list.** The CRM page says a CN consent starts at `accounts.zoho.com.cn`, so one client on `accounts.zoho.com` cannot reach it. **Measured:** the live `oauth/serverinfo` also names `ae`, `sg` and `inec`, which no doc names. **By default each data centre gets its own client secret.** An option in the console gives one secret to all | [multi-DC](https://www.zoho.com/accounts/protocol/oauth/multi-dc.html) · [multi-DC (developer)](https://www.zoho.com/developer/oauth/multi-dc-support.html) · [CRM multi-DC](https://www.zoho.com/crm/developer/docs/api/v8/multi-dc.html) · [serverinfo](https://accounts.zoho.com/oauth/serverinfo) |
| 10 | Revoke for Disconnect | `POST {accounts-server}/oauth/v2/token/revoke?token=<refresh token>`. The revoke touches one org only. **Not confirmed:** the success body, and whether the access tokens of that refresh token die with it. **Measured:** a fake token gives HTTP 400 with an HTML page, not JSON | [CRM revoke](https://www.zoho.com/crm/developer/docs/api/v8/revoke-tokens.html) · [Analytics revoke](https://www.zoho.com/analytics/api/v2/authentication/revoke-token.html) |
| 11 | Stages and pipelines | **A stage is a value of the one Deals Stage picklist.** The standard pipeline holds every value of that picklist. Pipelines belong to a layout, and one layout can hold many pipelines. One stage can sit in many pipelines, and it keeps one probability in all of them. The v8 sample shows one stage `id` in two pipelines. So one stage name is one stage across the pipelines. **Not confirmed:** that Zoho refuses two picklist values with one name. The API is `GET settings/pipeline?layout_id=`, and `layout_id` is mandatory. The key is `pipeline`, and each stage in `maps` has `display_value`, `actual_value`, `id`, `sequence_number` and `forecast_category` | [pipelines API](https://www.zoho.com/crm/developer/docs/api/v8/get-pipelines.html) · [multiple pipelines](https://help.zoho.com/portal/en/kb/crm/customize-crm-account/pipelines/articles/multiple-sales-pipeline) · [overview](https://www.zoho.com/crm/tutorials/multiple-sales-pipeline/overview.html) |
| 12 | Zoho's CRM MCP servers | §7.2 holds the answer. In short: one click works, with no step in the customer's Zoho console | §7.2 |
| 13 | Register the client | `api-console.zoho.com` → **Server-based Applications** → Client Name, Homepage URL and Authorized Redirect URIs → Client ID and Client Secret. The redirect URI must match the one in the console. Multi-DC is a set of switches on the Settings tab. **The console sets no scopes.** The consent request asks for them. **Not confirmed:** any Zoho review before users of other organizations can consent. No Zoho page names one | [register](https://www.zoho.com/crm/developer/docs/api/v8/register-client.html) · [authorization](https://www.zoho.com/accounts/protocol/oauth/web-apps/authorization.html) · [multi-DC](https://www.zoho.com/accounts/protocol/oauth/multi-dc.html) |
| 14 | A Notification API channel | `channel_expiry` is one week at most. With no value, or with more than a week, Zoho closes the channel after one hour. So CRM-Z8 must renew each channel within a week | [notifications](https://www.zoho.com/crm/developer/docs/api/v8/notifications/enable.html) |

**What changes in the adapter.** These are the places where a fact above does
not match the merged CRM-Z1 code. Each item names the slice that owns it.

1. **Remove `cn` from `ZOHO_DATA_CENTRES`** in `crm_sources/zoho/auth.py`, and
   change its comment from nine centres to eight. A CN org cannot consent
   through `accounts.zoho.com`. Do not add `ae`, `sg` or `inec` until a Zoho
   page names them. Until then a consent from them fails closed with
   `UntrustedHost`. Slice: CRM-Z2.
2. **Ask for one client secret for all data centres.** `OAuthClientConfig`
   holds one secret. The owner sets "Use the same OAuth credentials for all
   data centers" (`docs/ZOHO_OAUTH_SETUP.md`). With a secret for each centre,
   every centre but one answers `invalid_client`. No code changes.
3. **Correct a comment in `auth.py`.** `_is_token_throttle` says the throttle
   comes "often with HTTP 400". Kaizen #43 says 200. The code reads the body
   and not the status, so it is correct.
4. **Add `revoke` to `auth.py`** (CRM-Z2 already plans it). It posts to
   `{accounts_server}/oauth/v2/token/revoke`. Zoho documents the token in the
   query string, and httpx logs the URL. So try the form body first, and
   measure it. If Zoho needs the query, keep the URL out of every log line.
5. **Count 2 credits for `list_deleted`** in `crm_sources/zoho/client.py`.
   `_spend_credit` counts 1 for every call. Keep 1 credit for a refused call,
   because Zoho does not say, and the high count is the safe one. Slice: CRM-Z5.
6. **Build `credits_remaining`** in `client.py` from the
   `X-API-CREDITS-REMAINING` header of the last response. Zoho sends it only
   after half of the daily credits are spent. So the protocol in
   `crm_sources/base.py` changes to `int | None`. `None` means "Zoho has not
   reported it, so more than half is left". Slice: CRM-Z5.
7. **Build `deep_link`** in `client.py` as
   `https://crm.<accounts host without "accounts.">/crm/<domain_name>/tab/<tab>/<id>`.
   It needs an `org()` read of `GET /crm/{version}/org` (scope
   `ZohoCRM.org.READ`) at connect time, and `domain_name` in `provider_meta`.
   The tab of each module comes from `GET settings/modules` (scope
   `ZohoCRM.settings.modules.READ`). CRM-Z6 measures the full link on Fracktal
   before it ships.
8. **Delete "CRM-Z0 confirms the exact name"** from the `FIELDS_SCOPE` comment.
   The three settings scopes in `client.py` are correct as written.
9. **Keep `RECORDS_API_VERSION = "v2"` until CRM-Z3.** Then move the record
   reads to v8. Version 2 still serves. No Zoho CRM page that CRM-Z0 found
   gives it an end date. Five things change with v8:
   - `fields` becomes mandatory, with 50 API names at most. CRM-Z3 builds the
     list from `list_field_defs`. A module with more than 50 fields needs a
     second read for each page, or a smaller set of custom fields.
   - `sort_by` takes `Modified_Time`, so the keyset read stays as it is.
   - The offset fallback must send `page_token` after page 10. A stored
     cursor with a token past `page_token_expiry` starts its window again.
   - `_with_modified_since` sends RFC 1123. The docs show ISO 8601. Measure the
     RFC 1123 form on v8 with the `crm_app.md` §7.1 `curl` before the move. If
     v8 ignores it, change to ISO 8601 in that one helper.
   - `list_users` and `list_deleted` keep their shape on v8.
10. **Keep a reconcile for deletes in CRM-Z5.** Zoho keeps a recycle-bin row
    for 60 days. A connection that stops for longer loses deletes, and only a
    full id compare finds them.
11. **Share one access token across workers in CRM-Z2.** Zoho allows 10 token
    requests in 10 minutes. The single-flight lock of `ZohoSource` covers one
    instance only. So CRM-Z2 stores each refreshed token in
    `integration_connections`, and every worker reads it from there.
12. **Revoke the old refresh token on a reconnect in CRM-Z2.** Each consent
    makes a new one, and Zoho keeps 20 for each user and client. The 21st
    removes the oldest. That can kill a live connection of the same Zoho user
    in another Metorite org.
13. **Hold the concurrency low in CRM-Z5.** A record read with `sort_by` falls
    under the sub-limit of 10 for the org, and other apps of the customer use
    it too. One read at a time for each org is the safe default. The backoff
    of CRM-Z1 already handles `TOO_MANY_REQUESTS`.
14. **Add `"task": "Tasks"` to `ZOHO_MODULES`** only if a slice decides to mirror
    Zoho Tasks. CRM-S1 keeps follow-ups in `pm_tasks`, so the minimal scope
    set leaves Tasks out.
15. **Use Bulk Read for a first import of a large module in CRM-Z4.** One job
    costs 50 credits, and 50 record pages read 10,000 rows. So a module with
    more than 10,000 rows is cheaper in Bulk Read. Notes are not in Bulk Read
    and stay on the record read.

**What follows from the budget.** The mirror spends the customer's own credits,
so it must be a polite guest. The default sync budget is **10 % of the daily
credits**, which an org admin can change. The sync reads the remaining credits
and backs off before Zoho refuses it. Settings → CRM shows the credits used.

### 5.3 New tables

All tenant-scoped, with FORCE RLS, in the migrations of the slice that needs them.

| Table | Holds | Slice |
|---|---|---|
| `crm_settings` | One row per org: `mode`, sync interval, credit budget, the auto-lead switch | CRM-Z2 (mode can land in CRM-T5) |
| `integration_connections` | **General, not CRM-only** (D95.4, amended 2026-10-11). `provider`, `owning_app`, `scope_kind` (`org` or `member`), `member_email`, `status`, `provider_meta` (location, `accounts_server`, `api_domain`), `credentials_encrypted` (Fernet, through `key_store`), granted scopes, `connected_by`, `last_sync_at`, `last_error`. One store module is its only reader of the blob. The Integrations app (WS-54) reads this one registry. `crm_settings.connection_id` points at the row | CRM-Z2 |
| `crm_field_defs` | Entity, key, label, type, options, `source`, the provider's API name, position, visible | CRM-Z3 |
| `crm_pipelines` | Name, position, `ext_id`. `crm_deal_statuses` gains `pipeline_id` | CRM-S7, or CRM-Z3 if Zoho needs it first |
| `crm_sync_runs` | Started, finished, counts per entity, credits used, errors | CRM-Z5 |
| `crm_views` | Saved views, the `pm_views` shape | CRM-S2 |

Columns added to the five entity tables (expand only, nullable, R6):
`ext_source TEXT`, `ext_id TEXT`, `ext_modified_at TIMESTAMPTZ`,
`custom JSONB NOT NULL DEFAULT '{}'`, `currency` and `exchange_rate` on deals,
and `UNIQUE (organization_id, ext_source, ext_id)`. `zoho_id` stays until a
later contract release removes it.

### 5.4 The sync

| Step | What happens |
|---|---|
| Connect | An org admin clicks Connect, consents at Zoho, and returns. The callback checks the signed state (the email seam, `transport/signing.py`), stores the blob and sets the mode to Mirror |
| Import | The first import reads fields, pipelines and users, then every record. It shows a progress bar with an estimate and resumes after a pause (the D-EM-16 rule from Email) |
| Owner map | A Zoho user maps to a member by email. An unmatched owner keeps the name and shows "Not in Metorite" |
| Incremental | Every 10 minutes by default, per org. `If-Modified-Since` on a cursor per entity, plus the deleted list. A tenant that hides `Modified_Time` (Fracktal's) gets offset paging, so CRM-Z5 needs a periodic reconcile for it. The deleted list pages by offset too, and needs the same reconcile |
| Sync now | A button for an org admin. It refuses while a cycle runs for that org |
| Health | Each cycle writes one `crm_sync_runs` row. Settings → CRM reads it |
| Failure | A refresh failure sets `needs_reconnect`, stops the loop for that org and puts a need in the admin's bell. It never retries a dead token |
| Disconnect | Revoke the token at Zoho, delete the blob, keep the mirrored data read-only, and show "Last synced on <date>" |

Reuse from `sync_zoho.py`: the cursor rules, the SAVEPOINT for each record, and
the backoff with its retry count. Drop the push half from the Mirror v1 path.

### 5.5 What retires

When CRM-Z5 is live and Fracktal has chosen its mode, retire the global path
(CRM-Z11):

- `settings.zoho_*`, `.env.example`'s Zoho block, and `_persist_tokens` in `routes/oauth.py`
- `.zoho_token_cache.json`
- the read client `ingestion/sources/zoho/client.py`, which CRM-Z1 copies into `crm_sources/zoho/`
- the copy of each integration key into `os.environ` for Zoho (CR-6)
- the unwired nightly job `ingestion/scheduler.py::_run_zoho` and `scripts/zoho_sync.py`
- the Phase-0 graph normaliser in `ingestion/sources/zoho/normaliser.py`
- the shared-secret `/webhooks/zoho`
- the `zoho-crm` env form on Integrations

`crm_app.md` §7.4 lists the exact paths. Re-check each one at dispatch.

---

## 6. Native mode — what is missing

| Id | Missing | Why it matters | Notes |
|---|---|---|---|
| CRM-S1 | **Follow-ups in the one task store** | CR-11. A follow-up must show in My Tasks and Calendar with no sync | A task links to its CRM record through an entity ref. The timeline reads it from `pm_tasks` |
| CRM-S2 | **Saved views** | Every other list app has them | `pm_views` shape. WS-26i blocked this on tenancy, and CRM-T1 clears it |
| CRM-S3 | **CSV import** | The first thing a new customer does | The D80 file-importer rule. Reuse `project_import.md`'s seam. Dedupe by email and by domain |
| CRM-S4 | **Bulk edit** | Moving 50 deals one by one is not a product | The WS-26i-bulk contract in `crm_app.md` §9 exists. Re-audit it first |
| CRM-S5 | **Duplicate detection and merge** | Imports make duplicates | Native only. In Mirror the merge happens in the source CRM |
| CRM-S6 | **Custom fields editor** | Every company has its own fields | **Superseded by CRM-C4 (§20.7), 2026-10-13.** Do not dispatch it |
| CRM-S7 | **More than one pipeline** | CR-16. Sales and service often differ | Reopens D-CRM-11, which was agent-proposed |
| CRM-S8 | **Lead capture** | Leads must arrive without a person typing them | A public form endpoint per org, with a signed key and a rate limit. WhatsApp inbound. Auto-lead as a per-org setting, not a global flag |
| CRM-S9 | **Products, line items and quotes** | D22 scope | **Spec slice only.** No ticket until it has a section |
| CRM-S10 | **Field history** | "Who changed the amount?" | Reuse the Projects field-change pattern (H-88) |
| CRM-S11 | **Notifications** | A deal assigned to you, a deal gone stale, a task due | Through the shell's needs provider, never an app bell |
| CRM-S12 | **Currency** | A mirror brings deals in many currencies | Store the currency and the rate. Reports convert to the org's home currency |

---

## 7. How the CRM joins Metorite

The rule from `crm_app.md` §6 holds: **bind, do not rebuild.** The CRM keeps
its records. Every other concern belongs to the app that owns it.

| Metorite part | The join | Seam |
|---|---|---|
| **Projects, My Tasks, Calendar** | A CRM follow-up is a `pm_tasks` row with an entity ref to the deal, lead, contact or company. Done in one app is done in all three | The one task store (D52 to D54) |
| **Email** | The record timeline shows the caller's own threads with that address. "Create lead from this email". Auto-lead per org | `activities.py` email join. A mailbox stays private (D-EM-4) |
| **WhatsApp** | Link a WhatsApp contact to a CRM contact. An inbound chat from an unknown number can become a lead | `_KNOWN_SYSTEMS` already parses `crm:` refs |
| **People** | A record owner is a member. A Zoho owner maps to a member by email | `app_user` |
| **Chat** | `crm-assistant` is the app's `agent`. Read tools work in both modes. Write tools hide in Mirror mode | `apps/agents/agent-crm/`, `CrmEvidence.tsx` |
| **Shell** | Jobs, a search provider and a needs provider (§11) | `navigation_shell.md` §5 |
| **Reports** | CRM reports join the one report seam, so they can be saved, scheduled and sent | `projects_reports.md` (WS-27bn). Do not build a second builder |
| **Notes and meetings** | A meeting note can link to a deal, and the deal timeline shows it | Entity ref |
| **Admin** | Settings → CRM: mode, connection, pipelines, stages, fields, lost reasons, who sees the CRM | The Settings shell |
| **Billing** | The CRM is inside the ₹500 seat. AI insights spend credits | `launch_surface.md` §4 |
| **Export** | One CSV seam | `gateway/csv_export.py`, `@/lib/export` |
| **Integrations** | The Zoho connection is one row in the general registry. The Integrations app lists it beside every other connection | `integration_connections`, WS-54 |

### 7.1 Where a connection lives (orchestrator decision, 2026-10-11, owner told)

**Connect in the app, manage in one place.**

- **The connect flow lives in the app that needs it.** The CRM offers
  "Connect Zoho" on its first open and in Settings → CRM. The app knows its
  mode, its scopes and its import. Email and WhatsApp work the same way
  (D-EM-1).
- **The Integrations app (WS-54, specified next) is the admin console over one registry.** It
  lists every connection with its owner app, the member who connected it,
  the scopes, the health and the last sync. It offers reconnect and
  disconnect, and it links to the owning app for setup. It is also the home
  of a connection with no app, such as a general MCP server.
- **No customer key goes into `os.environ` or `.env`.** The Integrations page
  of today does that (O-GM-5, CR-6). WS-54 retires it for customer keys.

### 7.2 The REST API for the mirror, Zoho's MCP for agent actions

- **The mirror uses Zoho's REST API.** MCP is a tool call for an agent. It has
  no change feed, no deleted list and no bulk read. The insights, reports and
  search of §9 need the rows in Metorite. An MCP call for each question costs
  the customer's credits and time, and it fails when Zoho is down.
- **Agent actions in Zoho use Zoho's MCP (CRM-Z9).** Zoho runs MCP servers for
  Zoho CRM. A member signs in with OAuth, and Zoho applies that member's own
  roles. So Zoho decides who may change what, and Zoho keeps the tools. This
  replaces the plan to turn on our own writer for agent writes. Metorite's
  confirmation step still wraps each action.
- **Two checks come before CRM-Z9.** First, MCP injection reaches only the
  Copilot-SDK agents today, and D92 moves every agent to MAF (WS-8c). WS-54
  owns that fix. Second, Zoho's MCP must connect with one click, with no step
  in the customer's Zoho console. CRM-Z0 checks it, and the answer follows.

**What CRM-Z0 found (2026-10-11).**

- **What they are.** Zoho hosts four ready-made MCP servers for Zoho CRM. Data
  Insights reads and is read-only. Data Operations creates, reads, updates and
  deletes records, in bulk too, and converts leads. Module Customization
  changes modules, fields and layouts. Workflow and Process Automation changes
  workflow rules. Sources:
  [overview](https://www.zoho.com/crm/developer/docs/mcp/overview.html),
  [product page](https://www.zoho.com/crm/developer/mcp.html),
  [announcement](https://help.zoho.com/portal/en/community/topic/zoho-crm-with-built-in-mcp-support).
- **How a client connects.** Each server has one fixed remote URL that is the
  same for every customer, for example
  `https://zoho-crm-data-operations-60065097786.zohomcp.in/mcp/<key>/message`.
  Zoho's Claude Desktop guide adds that URL as a custom connector and then
  clicks Connect. It names no step in a Zoho console
  ([Claude setup](https://www.zoho.com/crm/developer/docs/mcp/setup/claude.html)).
- **Measured: the servers follow the MCP authorization spec.** A call with no
  token gets HTTP 401 and a `WWW-Authenticate` header that names the resource
  metadata. The metadata names an authorization server with a
  `registration_endpoint` (dynamic client registration), PKCE `S256`, the
  grants `authorization_code` and `refresh_token`, and a `revocation_endpoint`.
  So an MCP client registers itself. **The customer creates nothing in Zoho,
  and Metorite registers nothing by hand.** The one-click check passes.
- **The OAuth is per member.** The first tool call opens a Zoho sign-in.
  Zoho's overview says that each action stays inside the permissions of the
  user, and that a user can do only what the CRM role allows. So Zoho applies
  the member's own role.
- **The scopes are wide.** The metadata of Data Operations lists READ,
  CREATE, UPDATE and DELETE on every module, plus `ZohoMCP.tool.execute`.
  Metorite must keep its own list of the tools an agent may call, and leave
  every delete tool out of v1.
- **The cost.** "API calls executed through MCP consume API credits in the
  same way as standard API calls." So an agent action spends the same budget
  as the mirror. Zoho states no other price.
- **Not confirmed.** (a) The tool names. The server lists them only after
  sign-in. (b) The reach outside India. The URLs and the authorization server
  are on `zohomcp.in` and `mcp.zoho.in`, and Zoho says it rolls the feature
  out "in phases" to every data centre. Fracktal is on the IN data centre. (c)
  Whether a server-side client may hold the refresh token for a member. The
  metadata allows it, and no Zoho page says so.
- **There is a second product, and CRM-Z9 must not use it.** "Zoho MCP" at
  `mcp.zoho.com` makes a custom server in a console, and a Super Admin
  creates it. That is a step in the customer's console, and it breaks one
  click ([Zoho MCP setup](https://www.zoho.com/mail/help/mcp/mcp-server-configuration.html)).

**The decision for CRM-Z9: use Zoho's ready-made Data Operations server.** It
passes the one-click check, and Zoho applies the member's role. Each member
connects it once, as a `member` row in `integration_connections` (D95.4).
Metorite's confirmation step wraps each call. Metorite's list of allowed tools
refuses every delete.

**Fall back to our `writer.py`** only if the dispatch check of CRM-Z9 fails.
Three failures count:

1. An org outside the IN data centre cannot sign in.
2. The tool list has no write that v1 needs.
3. The agent runtime of WS-54 cannot do the MCP authorization flow.

---

## 8. UI and UX — one look

The CRM becomes a projection of the house look, not a surface with its own.
`workbench/control_plane/DESIGN_SYSTEM.md` and `AGENTS.md` beside it are the
contract.

### 8.1 Layout

| Region | Content | Component |
|---|---|---|
| Title bar | Rail toggle, "CRM", a subtitle with the mode ("Native", or "Synced from Zoho · 4 min ago"), New, and the tools | `AppTopBar` |
| Rail | Pipeline, Deals, Leads, Contacts, Companies, Activities, Reports. Saved views nest under each. Pipelines list when there are two or more | `RailRow`, `OverflowTip` |
| Main | Board, list or table for deals. List or table for the others. A filter bar with chips and saved views | `ModeSwitch`, the Projects `FilterBar` shape, `FilterPills` |
| Record | A docked side panel on desktop, a sheet on mobile. Header: name, stage, amount, owner. Tabs: Overview, Timeline, Related, Tasks | The `TaskPanel` pattern, `Modal` with `end` and `sheet` |
| States | Skeletons while loading, three empty states, toasts | `Skeleton*`, `EmptyState`, `useToast` |

### 8.2 The changes, by rule

| Rule | Today | After | Slice |
|---|---|---|---|
| 11 `AppTopBar` | Old Settings header | `AppTopBar` with the rail toggle | CRM-U1 |
| 12 `RailRow` | Tabs across the top | A rail of views | CRM-U1 |
| 8 primitives | 6 hand-rolled overlays | `Modal` and `ConfirmDialog` | CRM-U2 |
| 3 controls | Raw `<select>` and checkboxes | `Select`, `SelectButton`, `Checkbox` | CRM-U2 |
| 4 one vocabulary | `TONES` in `board.ts` | `statusAccent`. Delete the `sharedTaskUi.test.ts` exemption | CRM-U3 |
| 7 categorical | No rule | Sources and tags through `categoricalAccent` | CRM-U3 |
| shared drop | Own drag code | `lib/boardDrop.ts` | CRM-U3 |
| 9 one read cache | Fetch in a zustand store | `useCachedResource`, `invalidate()` after a write | CRM-U4 |
| 10 shell | No manifest | §11 | CRM-L1 |

### 8.3 New surfaces

- **The first open (CRM-U5).** Two cards: "Use Metorite as your CRM" and
  "Connect your CRM". Under the second, Zoho is live and the others show
  "Coming soon", which is the Gmail precedent (D-EM-35).
- **The connect flow (CRM-Z7).** Copy WhatsApp's guided `/whatsapp/connect` and
  Email's `ConnectEmptyState`. The steps are consent, import with progress, and
  done.
- **Mirror marks (CRM-Z7).** A lock on each mirrored field, an "Open in Zoho"
  link, an "Only in Metorite" badge, and the last sync time in the subtitle.
- **Settings → CRM (CRM-U6).** `PipelineSettings` moves here from the tab
  strip. Add the mode, the connection health (last sync, next sync, credits
  used, errors) and the field map.

### 8.4 The gate

The conformance suite reads 8 regexes, and nothing tests layout. So before
each UI PR, run the `visual-review` skill. Look at the CRM in light mode, at
compact density, under a changed accent, at four widths down to mobile, and
beside Projects. Every baseline in `conformance.test.ts` for `app/crm/` must
go down, and never up.

---

## 9. Insights and AI

Every insight reads the same tables, so it works in both modes. That is the
reason a Mirror customer pays.

| Id | Insight | What it shows | Cost |
|---|---|---|---|
| CRM-I1 | **Pipeline health** | Stale deals, slipped close dates, deals with no next step, coverage against target | No model |
| CRM-I2 | **Forecast and targets** | Weighted forecast by month and owner, against a target per member | No model. Needs a `crm_targets` table |
| CRM-I3 | **Deal brief** | A short summary of one record from its timeline, emails and tasks, with the next step | Credits, on demand |
| CRM-I4 | **Weekly digest** | Pipeline change, wins, losses, risks. Sent by email or WhatsApp | The report send seam (H-111). Credits |
| CRM-I5 | **Ask your CRM** | Questions in chat. "Which deals over ₹5 lakh have had no contact in 3 weeks?" | `crm-assistant`. A big question goes through WS-48's narrowing |
| CRM-I6 | **Data quality** | Missing fields, duplicates and dead contacts, with a score | No model |

⚠️ **The product's own AI is not metered today** (H-171). Each AI insight above
must go through the meter before it ships, or it is free forever.

---

## 10. Security and tenancy

1. **Tenancy is a row** (D15). Every `crm_*` table has `organization_id` and
   FORCE RLS. Each read and write runs in `tenant_session()`.
2. **No tenant and no identity come from the request** (R5).
3. **A credential stays in one row.** It is Fernet-encrypted through
   `key_store`. It never reaches `os.environ`, `.env`, a disk cache, a log or
   the browser.
4. **The OAuth state is signed** with the org, the member, the provider and a
   10-minute expiry. Reuse `routes/email/transport/signing.py`, and give it a
   keyword-only `purpose` argument. The email purpose stays the default. The
   CRM uses `crm-oauth-state:v1`, so an email state never passes the CRM
   check. `test_email_oauth_state.py` must stay green.
5. **Only an org admin connects, disconnects or changes the mode.** The floor
   is `admin:access:manage`, as the Zoho routes use today.
6. **Who sees the CRM is an admin choice** (Q3). A mirror copies everything
   the connecting Zoho user sees, and Zoho's own roles do not cross over. So
   the default must not be "every member".
7. **A webhook finds its tenant from a signed URL,** never from the body. This
   is the Email lesson (O-GM-4). It applies to CRM-Z8 only.
8. **The CRM agent never queries the database or the provider.** It calls the
   `/crm` routes as the member.

---

## 11. Shell manifest (R9)

| Field | Value |
|---|---|
| `href` | `/crm` |
| `label` | CRM |
| `feature` | `crm` |
| `launch` | `live` since 2026-10-11 (CRM-L2) |
| `team` | `across` |
| `blurb` | "Track leads and deals, or mirror your CRM" |
| `keywords` | crm, sales, deal, lead, pipeline, contact, company, zoho |
| `jobs` | `crm.new_lead`, `crm.new_deal`, `crm.log_call`, `crm.find_record`. Each opens a form and never saves |
| `search` | `crm`. A server provider that searches the four entities in the caller's tenant |
| `needs` | `crm`. Stale deals, deals assigned to me, a connection that needs a reconnect (admins only) |
| `cards` | Pipeline summary for Home (later) |
| `home` | `/crm/home`, behind `APP_HOME_ORGS`. `navigation_shell.md` §4.6.9a owns the CRM Home. AH-4 built its read, `GET /crm/home`. AH-5 draws the page |
| `agent` | `crm-assistant` |

The jobs go into both lists, `src/lib/shell/registry.ts` and
`gateway/routes/shell/intent.py`, in one PR. `test_shell_intent.py` holds them
equal. The CRM never joins `SEAM_DEBT`.

---

## 12. Owner setup (OWNER-GATE)

These acts are the owner's. An agent writes the runbook and stops.

| Act | Why it is the owner's | Slice |
|---|---|---|
| ✅ Confirm D95 and answer Q1 to Q7 | Product shape. **Done 2026-10-11** | Before CRM-T1 |
| Register Metorite's Zoho OAuth client, with multi-DC on and the redirect URL | A third-party account | CRM-Z0 runbook `docs/ZOHO_OAUTH_SETUP.md`, then the owner (H-297) |
| Drop the client id and secret into `~/.metorite/secrets` | Credentials. An agent pushes them with `scripts/secrets.sh` | CRM-Z2 |
| Connect a real customer's Zoho for the first time | A third party's data (§3a rule 3) | CRM-Z5 |
| Pick Fracktal's mode | Fracktal is customer zero (D36) | Q4 |
| Promote `/crm` from `preview` to `live` | §6.0 C3, H-21 | CRM-L2 |
| Turn on write-back for any org | An outward write to a customer's system of record | CRM-Z9 |
| Connect Fracktal's Zoho again, to give the new read scopes. CRM-Q5 adds Tasks, and CRM-Q6a adds the other modules. One consent after CRM-Q6a covers both | A third party's data (§3a rule 3) | CRM-Q5, CRM-Q6a (§18.7) |

---

## 13. Tickets

### 13.1 The order

```
CRM-0 ─► CRM-T1 ─► CRM-T2 ─► CRM-T3 ─► CRM-T4 ─► CRM-T5
                                                   │
              ┌────────────────────────────────────┼──────────────────┐
              ▼                                    ▼                  ▼
     UI: U1 ► U2 ► U3 ► U4 ► U5 ► U6     Mirror: Z0 ► Z1 ► Z2 ► Z3 ► Z4 ► Z5 ► Z6 ► Z7
              │                                                       │
              └──────────────────────► CRM-L1 ◄───────────────────────┘
                                          │
                                       CRM-L2 (owner)
                                          │
                      Native S1–S12, insights I1–I6, Z8–Z11 in any order
```

CRM-0 and the T slices are milestone **M1** (a second org can exist safely).
The U, Z and L slices are milestone **M4** (the apps we sell).

### 13.2 Phase 0 — close the leak now

| Id | What | Gate | Done when |
|---|---|---|---|
| **CRM-0** ✅ built 2026-10-11 | A kill switch. `CRM_ENABLED` (default OFF) makes every `/crm` route answer 404, the nav hide CRM, and `crm-assistant` refuse. An allowlist of organization ids, `CRM_ORGS` (or `*`), turns it on for named orgs only. This is the repo idiom (`whatsapp_assistant_orgs`) | 🟢 AGENT-SAFE to build. The flag stays OFF for every org until CRM-T4 merges | A member of an org outside `CRM_ORGS` gets 404 on each of the 4 entity lists, a create and the agent's `search_crm`. Fence: `tests/unit/test_crm_kill_switch.py`, measured red first |

### 13.3 Phase 1 — the tenant port (§4)

| Id | What | Gate | Done when |
|---|---|---|---|
| **CRM-T1** ✅ built 2026-10-11 | The rename (§4.1) and the tenant column, RLS and per-tenant keys (§4.2), in one migration. The code sweep for the rename in the same PR: routes, agent, UI types, fakes, tests | 🟢 AGENT-SAFE. After CRM-0 is merged and deployed | `HOMONYM_BLOCKED` is empty. `test_tenancy_boundary.py` and `test_tenant_coverage.py` pass with the CRM tables scoped. A fresh install, an upgrade and a replay give the same schema (the `test_gtd_rename_upgrade.py` shape) |
| ~~**CRM-T2**~~ | ✅ **Already true** (audit, 2026-10-11). Every request handler uses `_tenant_session` (`test_db_engine_seam.py:359-361`). `_get_db` stays only in the three background paths, and CRM-T3 removes them | — | Moved into CRM-T3 |
| **CRM-T3** 🔨 built 2026-10-11, narrowed (not merged) | The three background paths bind their tenant (§4.3). The auto-lead step and the broker push handler bind it now. The sync loop fails closed: it starts no task, and `POST /crm/sync/zoho` answers 409. CRM-Z5 builds the sync binding and the advisory lock | 🟢 AGENT-SAFE. ⚠️ Touches the sync loop, which `work_plan.md` §6 WS-26 (a) gates while it runs. On prod it does not run (0 cursors) | `test_crm_sync_tenancy.py`: an auto-lead run for an org-B mailbox writes an org-B lead, and org A reads none of it. The broker handler bound to org A refuses an org-B row with no Zoho call. `test_db_engine_seam.py` exempts only `sync_zoho.py`, which no path reaches until CRM-Z5. H-201's CRM bullets point at CRM-Z5 |
| **CRM-T4** ✅ built 2026-10-11 | R8: a real-database suite for the CRM. Offboarding purges CRM rows | 🟢 AGENT-SAFE | `test_crm_tenancy_r8.py` on the dev DB: org B reads 0 of org A's rows on every list, `WITH CHECK` refuses a cross-org insert, an unbound session reads 0 rows. `test_org_purge_tenant.py` covers the CRM. Each case red first |
| **CRM-T5** ✅ built 2026-10-11 | Per-org seeds of stages and lost reasons, in the write that sets the mode to `native`. Stage and lost-reason writes need `admin:access:manage` (CR-10). `crm_settings` with `mode` and `access` (Q3). Groups resolve through the Projects grant model (D12) | 🟢 AGENT-SAFE | An admin sets a new org to Native, and the org gets its own 6 deal stages, 5 lead stages and 6 lost reasons. A member who is not an admin gets 403 on `POST /crm/statuses/deal`. With `access = admins`, a member gets 403 on every `/crm` route |

**For CRM-T4 (found in CRM-T1, 2026-10-11).** Intra-CRM FKs (`company_id`, `deal_id`, `status_id` and others) can point at another tenant's row, because referential checks bypass RLS. A composite `(organization_id, id)` key closes it. CRM-T4 measured the gap: `POST /crm/contacts` accepts another org's `company_id`. `test_crm_tenancy_r8.py::TestTheForeignKeyGap` is a strict xfail that fences it. The key itself is still open work.

**CRM-T4 result (2026-10-11).** The RESTRICT hazard on `status_id` did not reproduce with the bare cascade on Postgres 16, because the check runs after the cascade removes the records. `purge_tenant_organization` still deletes `crm_activities`, `crm_deals` and `crm_leads` for its own org first, so it does not rest on that order. Each delete names the org, because a role that bypasses RLS would delete every org's rows. The receipt `kept` list never named the CRM.

### 13.4 Phase 2 — the one look (§8)

| Id | What | Gate | Done when |
|---|---|---|---|
| **CRM-U1** ✅ built 2026-10-11 | `AppTopBar` and the rail of views. Tabs leave | 🟢 AGENT-SAFE | `app-title-bar.spec.ts` covers `/crm`. `railRows.test.ts` lists the CRM rail. Visual review passes |
| **CRM-U2** ✅ built 2026-10-11 | `Modal`, `ConfirmDialog` and the `ui/` controls replace the hand-rolled ones | 🟢 AGENT-SAFE | The 5 dialog files join `CONVERTED` in `conformance.test.ts`. The `PipelineSettings` rows in `SELECT_DEBT` and `CHECKBOX_DEBT` are deleted, not set to 0. `grep "fixed inset-0" src/app/crm` finds nothing |
| **CRM-U3** | Stage colour through `statusAccent`, categories through `categoricalAccent`, drops through `boardDrop.ts` | 🟢 AGENT-SAFE | `TONES` is gone. The `SCOPE` regex in `sharedTaskUi.test.ts:479` includes `app/crm/`, the comment at lines 467-477 is deleted, and the suite passes |
| **CRM-U4** | Reads through `useCachedResource`. Skeletons and `EmptyState` | 🟢 AGENT-SAFE | `dataCache.test.ts` patterns hold. No "Loading…" text remains |
| **CRM-U5** ✅ built 2026-10-11 | The first-open choice (§8.3). Built as: an admin sees two cards, and a member sees "An admin must set up the CRM first." With `CRM_MIRROR` off, only the Native card shows. `GET /crm/connection` now carries `mode`, because `GET /crm/settings` is for admins only | 🟢 AGENT-SAFE | An org with no mode sees the two cards. Native sets the mode and opens the pipeline |
| **CRM-U5b** ✅ built 2026-10-11 | Change CRM setup (§3.4). `PATCH /crm/settings {"mode": null}` returns the org to no mode. It needs 0 rows in the five record tables and no Zoho connection that is `connected`, else 409 `crm_has_records` or `crm_connected`. The same transaction clears `mode` and `connection_id` and deletes the stages and lost reasons. `access` stays. An admin sees a "CRM setup" card in Settings with a "Change CRM setup" button and a confirm | 🟢 AGENT-SAFE | `test_crm_u5b_r8.py` on a real database. Reset removes the 17 rows, and Native again seeds them. A lead or a connected Zoho gives 409 |
| **CRM-U6** | Settings → CRM. `PipelineSettings` moves there | 🟢 AGENT-SAFE | Only an admin sees the page. Stages, lost reasons and the mode work from it |

### 13.5 Phase 3 — the Zoho mirror (§5)

| Id | What | Gate | Done when |
|---|---|---|---|
| **CRM-Z0** ✅ docs built 2026-10-11 (the owner's registration is still open, H-297) | Verify the four open Zoho facts (§5.2). Write the runbook to register the client | 🟢 AGENT-SAFE (docs). 🔴 registration is the owner's | §5.2 lists each fact with its source. The runbook is in `docs/` |
| **CRM-Z1** ✅ built 2026-10-11 | `crm_sources/` with the protocol and the Zoho adapter: data centre, paging, rate limits, credits. No global credential | 🟢 AGENT-SAFE | `test_crm_sources_no_global_creds.py` passes. A 429 and a `TOO_MANY_REQUESTS` back off, measured with a fake server |
| **CRM-Z2** ✅ built 2026-10-11 | `integration_connections` and `crm_settings.connection_id`. The `purpose` argument on the signing seam. Revoke in the protocol. Connect, callback, refresh, disconnect, reconnect. Behind `CRM_MIRROR` (OFF). Built as: the callback route is `/crm/oauth/zoho/callback`, so the `/api/crm` proxy reaches it at the URI in the owner runbook. A dedicated BFF route for that redirect is still open (CRM-Z7). The fence on the blob names the table `integration_connections`, because the email and WhatsApp tables have a column with the same name. The review fixes: a blob that the key cannot open blocks neither a reconnect nor a disconnect, and the shared token marks it `needs_reconnect` with the code `undecryptable`. The callback revokes the old token only after the save commits. `PATCH /crm/settings` writes only if the mode is still the one it read, else it answers 409. ⚠️ **Before `CRM_MIRROR` goes on:** measure the revoke on a live Zoho. The form body is not measured, and a revoke that Zoho ignores fails with no sign (§5.2 item 4). The access log also records the consent `code` of the callback, so mask it | 🟢 AGENT-SAFE to build. 🔴 needs the owner's client | A tampered state is refused. A refresh failure sets `needs_reconnect`. The blob never appears in a log or response (fence) |
| **CRM-Z3** ✅ built 2026-10-11. `crm_pipelines` did not land: a Zoho pipeline is a subset of the one Stage picklist, so CRM-S7 adds it. The write guard moved to CRM-Z6 | The mirror columns, `crm_field_defs`, and pipelines if Zoho needs them | 🟢 AGENT-SAFE | R8: an upsert on `(organization_id, ext_source, ext_id)` is idempotent. Two orgs import one Zoho id with no collision |
| **CRM-Z4** ✅ built 2026-10-11. Built as: the first import skips the deleted list, because nothing is mirrored yet. It opens the deleted window at the start of the import instead. The estimate uses `actions/count` (v8), which is not measured on a live tenant. Bulk Read (§5.2 item 15) is not built. The import mirrors the Stage and Lead_Status picklists into the status tables first | The first import, with progress, estimate and resume. The owner map | 🟢 AGENT-SAFE | A paused import resumes with no duplicate. Counts per entity match the source |
| **CRM-Z5** ✅ built 2026-10-11. Built as: the interval (10 minutes) and the credit budget are constants, because `crm_settings` has no column for them. The budget assumes the Free edition (5,000 credits a day), so a sync may spend 500 in 24 hours. A run that spends credits spaces the next run, up to 6 hours. A module that hides `Modified_Time` is not listed by an incremental run. Only the reconcile reads it, once in 24 hours, and it resumes across runs. A reconcile deletes only a row that two complete walks in a row did not read (two strikes). It refuses to delete, with a `refused` count, when the Zoho count is unknown (`count_unknown`), when its walk read fewer records than that count, when it read nothing, or when it would delete more than 20 % of more than 10 local rows. A record that fails to write is read again for 5 runs, one page for each run, and then it expires. The status route counts it in `failed`. The old two-way engine in `sync_zoho.py` stays as unreachable code until CRM-Z11. A reconcile also runs after 50 days without a good run | The incremental loop per org, Sync now, the credit budget, `crm_sync_runs`. From CRM-T3: one `tenant_session(org)` per step, the advisory lock in place of `_cycle_lock`, and a working `POST /crm/sync/zoho` | 🟢 AGENT-SAFE to build. 🔴 first real customer connect is the owner's | Two orgs sync on one loop with no crossover. A run stops at its budget |
| **CRM-Z6** ✅ built 2026-10-11. Built as: deep links move to CRM-Z7 after the sync stores the org domain | Read-only enforcement in Mirror mode, "Only in Metorite" items, deep links | 🟢 AGENT-SAFE | `test_crm_mirror_readonly.py`: each write route returns 409 on a mirrored field, for each of the 4 entities. A Metorite-only note saves |
| **CRM-Z7** ✅ built 2026-10-11 (narrowed) | The mirror UI: connect flow, mirror marks, custom fields in the panel and the filters, sync health. Built as: the BFF route `api/crm/oauth/zoho/callback` passes the 302 on with a relative Location. The title bar names the mode. A banner asks for a new consent, and a bar shows the import. The Settings view holds the connection panel, with Sync now and Disconnect. A mirrored record shows locked fields, and its deal cannot be dragged. Notes and calls stay open and carry an "Only in Metorite" badge. A 409 from the write guard shows as a toast. Left: the "Open in Zoho" link, the custom-field filters and the field map | 🟢 AGENT-SAFE | Visual review passes. A custom field filters a list |

### 13.6 Phase 4 — launch

| Id | What | Gate | Done when |
|---|---|---|---|
| **CRM-L1** | The shell manifest (§11): jobs in both lists, the search provider, the needs provider | 🟢 AGENT-SAFE | `test_shell_intent.py::TestOneJobList` passes. `nav.test.ts` passes with `team` and `blurb` set |
| **CRM-L2** ✅ built 2026-10-11 (owner decision in chat: "Promote CRM to live now"). Built as: `/crm` is `live` in `nav.ts`, `launch_surface.md` §2, `LIVE_SET`, `APP_BAR_HOME` and the e2e `PAGES`. `CRM_ENABLED` turns on for each org, and the mirror stays Fracktal-only through the new list `CRM_MIRROR_ORGS`. It has the grammar of `CRM_ORGS`, and an empty list allows no org. `require_crm_mirror`, the sync loop and `engine.acquire` use `crm_mirror_allowed(org)`, so an org outside the list gets 404 on `/crm/connection*`, the callback and `/crm/sync/*`. A member without access sees "The CRM is not open to you yet". An admin sees the new Access panel in CRM settings. CRM-L1 is built in part: only the job `new-lead` (both lists) exists. The jobs `new-deal`, `log-call` and `find-record`, the search provider and the needs provider are not built | 🔴 OWNER-GATE (H-21) | `launch_surface.md` §2, `LIVE_SET`, `APP_BAR_HOME` and the e2e `PAGES` agree. `CRM_ENABLED` turns on for every org |

### 13.7 After launch, in any order

The Native slices **CRM-S1 to S12** (§6). The insights **CRM-I1 to I6** (§9).
And four mirror slices:

| Id | What | Gate |
|---|---|---|
| **CRM-Z8** | Near-real-time: Zoho's Notification API starts a targeted pull | 🟢 AGENT-SAFE. A signed URL per org (§10.7) |
| **CRM-Z9** | Agent actions in Zoho through Zoho's MCP (§7.2), behind Metorite's confirmation step. Our `writer.py` stays as the fallback if Zoho's MCP fails the CRM-Z0 check | 🔴 OWNER-GATE to turn on for any org |
| **CRM-Z10** | "Make Metorite your CRM": Mirror to Native (§3.4). Z10 must rewind `processed_watermark`, because Mirror mode skips auto-lead mail | 🟢 AGENT-SAFE to build. 🔴 Fracktal's run is the owner's |
| **CRM-Z11** | Retire the global Zoho path (§5.5) | 🟢 AGENT-SAFE, after CRM-Z5 is live |

The second provider (Q5) gets its own slice list, on the seam of §5.1.

---

## 14. Verification commands

Run these from the worktree root. Start the dev DB first, or the R8 suites skip
and the run still reads green.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"

# Tenancy and the CRM backend
uv run pytest tests/unit/test_crm_kill_switch.py tests/unit/test_crm_tenancy_r8.py \
  tests/unit/test_crm_sync_tenancy.py tests/unit/test_tenancy_boundary.py \
  tests/unit/test_tenant_coverage.py tests/unit/test_org_purge_tenant.py
uv run pytest tests/unit/test_crm_routes.py tests/unit/test_crm_pipeline.py \
  tests/unit/test_crm_zoho_import.py tests/unit/test_crm_zoho_sync.py

# The mirror
uv run pytest tests/unit/test_crm_sources_no_global_creds.py tests/unit/test_crm_mirror_readonly.py

# The adaptive mirror (§18.7): CRM-Q6a, CRM-Q6b, CRM-Q7a and CRM-Q7b
uv run pytest tests/unit/test_crm_module_records_r8.py tests/unit/test_crm_modules_routes_r8.py \
  tests/unit/test_crm_field_rules_r8.py tests/unit/test_crm_field_map_ai.py \
  tests/unit/test_crm_upsert_from_source_fence.py tests/unit/test_internal_ai_is_routed.py \
  tests/unit/test_crm_mirror_readonly.py tests/unit/test_tenancy_boundary.py \
  tests/unit/test_tenant_coverage.py tests/unit/test_org_purge_tenant.py \
  tests/unit/test_crm_sync_health_r8.py
uv run ruff check apps/services/gateway/gateway/routes/crm apps/services/gateway/gateway/crm_sync \
  apps/services/gateway/gateway/crm_sources

# The shell
uv run pytest tests/unit/test_shell_intent.py

# The daily-use UX (§19): CRM-X1, CRM-X2, CRM-X3 and CRM-X4
uv run pytest tests/unit/test_crm_find_and_page_r8.py tests/unit/test_crm_export.py \
  tests/unit/test_shell_search.py tests/unit/test_shell_search_crm_r8.py \
  tests/unit/test_shell_intent.py tests/unit/test_auth_me_shell.py \
  tests/unit/test_crm_next_activity_r8.py tests/unit/test_crm_mirror_readonly.py
# The vitest files of §19 (crmX1, runActivity, seams, nextActivity, crmX4,
# recordNav, timeline, urlState, format) run in the `npx vitest run` below.

# The UI
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
npx playwright test e2e/app-title-bar.spec.ts
```

Then run the `visual-review` skill on `/crm` (§8.4).

---

## 15. Fences (R7)

| Rule | Fence | New or existing |
|---|---|---|
| An org outside `CRM_ORGS` cannot reach the CRM | `test_crm_kill_switch.py` | New (CRM-0) |
| Every `crm_*` table is tenant-scoped | `test_tenancy_boundary.py`, `test_tenant_coverage.py` | Existing, widened |
| Org B reads none of org A's CRM rows | `test_crm_tenancy_r8.py` | New (CRM-T4), R8 |
| The rename answers install, upgrade and replay | the `test_gtd_rename_upgrade.py` shape | New (CRM-T1) |
| A background CRM path binds its own tenant | `test_crm_sync_tenancy.py` | New (CRM-T3) |
| Only the members that the admin picks can open the CRM. Only an admin manages stages, lost reasons and the mode | `test_crm_access.py`, `test_crm_access_r8.py` | New (CRM-T5), R8 |
| An adapter reads no global credential | `test_crm_sources_no_global_creds.py` | New (CRM-Z1) |
| Mirror mode refuses a write to a mirrored field | `test_crm_mirror_readonly.py` | New (CRM-Z6) |
| The CRM uses the shared stage colours | `sharedTaskUi.test.ts`, exemption deleted | Existing (CRM-U3) |
| The CRM adds no hand-rolled control | `conformance.test.ts` baselines | Existing (CRM-U2) |
| The CRM jobs agree on both sides | `test_shell_intent.py::TestOneJobList` | Existing (CRM-L1) |
| The live list agrees with the spec | `nav.test.ts` | Existing (CRM-L2) |
| Only the sync writes a generic module record, and org B reads none of org A's | `test_crm_module_records_r8.py`, `test_crm_mirror_readonly.py`, `test_crm_upsert_from_source_fence.py` | New (CRM-Q6a), R8 |
| A field rule never overwrites a column of the fixed map, and only an admin decides one | `test_crm_field_rules_r8.py` | New (CRM-Q7a), R8 |
| The field-map model call reads no record value, and goes through the Router | `test_crm_field_map_ai.py`, `test_internal_ai_is_routed.py` | New (CRM-Q7b) |
| A list search matches the company of a deal and a phone number, pages with no duplicate, and stays in its tenant. The owner list holds every member | `test_crm_find_and_page_r8.py` | New (CRM-X1), R8 |
| The list and the CSV keep one column set, with Stage and Last touched | `test_crm_export.py` | Existing, widened (CRM-X1) |
| "Load more" adds no row twice, and the owner filter lists an owner with no row on screen | `crmX1.test.ts` | New (CRM-X1) |
| Cmd-K shows a CRM record only to a member that the CRM router admits, and only from that member's tenant | `test_shell_search.py`, `test_shell_search_crm_r8.py` | Existing, widened, and new (CRM-X2), R8 |
| The jobs `new-deal`, `log-call` and `find-record` agree on both sides | `test_shell_intent.py::TestOneJobList`, `test_auth_me_shell.py` | Existing (CRM-X2) |
| A run of `crm-assistant` counts on the CRM | `runActivity.test.ts` | Existing, widened (CRM-X2) |
| The CRM mounts no palette and no ⌘K listener | `seams.test.ts` | Existing (CRM-X2) |
| One statement finds the next activity of a whole board, and Zoho and native tasks count alike | `test_crm_next_activity_r8.py` | New (CRM-X3), R8 |
| The chip of a card reads overdue, today, later or none by the day rule | `nextActivity.test.ts` | New (CRM-X3) |
| No CRM file holds a raw `<input>`, `<textarea>` or `<select>`, and a phone link holds only digits | `crmX4.test.ts` | New (CRM-X4) |
| `j` and `k` step through the list behind the record, and stop at each end | `recordNav.test.ts` | New (CRM-X4) |

---

## 16. Proposed decisions and owner questions

### D95 — The CRM has two modes, and a mirror is a product (2026-10-11)

*Owner directive 2026-10-11. The agent proposed the details. The owner read the
plan and wrote: "if you are clear about the CRM implementation, then you can go
ahead and start implementing it". The owner added two requirements. AI agents
must run their inference over the Zoho data, and that data must sync into the
Metorite CRM. §3.5 meets both. So the owner took the recommendations below,
and D95 is in `work_plan.md` §3.*

- **D95.1 Two modes per org.** Native or Mirror (§3). This replaces
  `crm_app.md` §1's end state, "Zoho is retired", as the product's end state.
  A company can keep its CRM. For Fracktal, retirement is still an option, as
  CRM-Z10.
- **D95.2 The rename.** `crm_organizations` becomes `crm_companies` and the
  business column becomes `company_id`. `organization` then means the tenant
  only (§4.1).
- **D95.3 Mirror v1 reads only** (§3.2). This narrows D-CRM-7. The write path
  that D-CRM-7 built stays, and it is off for every org until CRM-Z9.
- **D95.4 One connector seam** (§5.1). A provider is an adapter, and the
  credential lives in `integration_connections` only (amended 2026-10-11: the store is general, so the Integrations app reads one registry).
- **D95.5 CRM follow-ups live in `pm_tasks`** (CRM-S1). This applies D52 and
  D53 to the CRM. It needs no new rule.

**Why D52 does not forbid this.** D52 retired ClickUp because Metorite is the
PM system of record. A CRM mirror is a different case. The customer keeps
their CRM, and Metorite reads it. D52.4 already allows a read-mostly mirror of
Zoho and Gmail. D95.3 stays inside that.

### Owner questions

| Id | Question | Answer (2026-10-11) |
|---|---|---|
| **Q1** | Mirror v1: read only, or two-way from the start? | **Read only** (D95.3). Write-back is CRM-Z9 |
| **Q2** | Accept the in-migration rename (§4.1) under R6, because the tables are empty and the app is `preview`? | **Yes** |
| **Q3** | Who sees the CRM in an org: every member, or the members an admin picks? | **The admin picks, and the default is admins only.** `crm_settings.access` holds `admins`, `everyone` or a list of group slugs. One router dependency beside `feature:crm` reads it (CRM-T5) |
| **Q4** | Fracktal: Native, or Mirror of its Zoho? | **Open.** Fracktal picks on its first open. The recommendation is Mirror first |
| **Q5** | Which CRM comes after Zoho? | **Open.** Not needed until the Zoho mirror is live |
| **Q6** | The default sync budget: 10 % of the customer's daily Zoho credits? | **Yes**, and an admin can change it |
| **Q7** | Is the mirror inside the ₹500 seat, with AI insights on credits? | **Yes**. No new SKU |

---

## 17. What this plan did not do

- **It did not run the HANDOFF checks.** 102 entries are open. This session
  read H-201 only, because CRM-T3 closes part of it.
- **It did not re-audit the WS-26i-bulk contract** in `crm_app.md` §9. CRM-S4
  must do that first.
- **It read one key in the box `.env`.** `CRM_ZOHO_SYNC=false`, and no Zoho
  refresh token is set. It printed no secret.

---

## 18. Zoho parity and the adaptive mirror (2026-10-12)

**Bottom line.** The mirror must work for every Zoho edition, from Free to
Enterprise and Ultimate, and for every customer's own modules and fields. So
the mirror reads the shape of the customer's Zoho first, then maps what it
knows by fixed rules. A generic store holds the rest. An AI assistant proposes
a mapping where the rules do not know, and an admin approves it. The sync
applies saved rules only.

**The layout.** The CRM uses the words that Zoho users know: one **Deals**
view with a board or list switch and a pipeline picker. A separate "Pipeline"
row does not exist.

**Why.** On 2026-10-12 the owner reported three things. Pipeline settings did
not open. "Pipeline" read as a third object beside Leads and Deals. The CRM
did not have the views and settings that a Zoho mirror needs.

The owner then asked for comprehensive research. They also asked for a mirror
that adapts to each customer's Zoho tier, with AI help where the mapping is not
clear.

### 18.1 What the research found

The research was done on 2026-10-12. It read the documentation of Zoho CRM, the
Zoho API v8, HubSpot, Salesforce, Pipedrive, Attio, Close and Freshsales, and
buyer guides. The full note stays outside the repository, because it is a
working note.

1. **A pipeline is not an object in Zoho.** It is a property of a Deal. A Deal
   has a `Pipeline` field and a `Stage` field. A pipeline is an ordered subset
   of the one Stage picklist, attached to a layout. Leads have no pipeline.
   They have one flat `Lead_Status` picklist.
2. **The layout of our CRM shows one entity twice.** The rail row "Pipeline"
   is the deal board, and the rail row "Deals" is the deal list.
3. **The mirror flattens the customer's Zoho.** We keep one list of deal
   stages, with no pipeline. `crm_field_defs` (migration 244) is written and
   never read. Tasks, converted leads, deal contact roles, Products, Quotes,
   attachments and custom modules are not mirrored. A record shows no related
   lists. The list views have no saved views, and no filter on a custom field.
4. **Zoho differs by edition.** The modules, the number of pipelines, the
   custom modules, the API credits and the concurrency all change with the
   edition. A mirror that assumes one edition breaks on another.

### 18.2 Owner answers (2026-10-12, in chat)

| Question | Answer | Effect |
|---|---|---|
| Fracktal's Zoho edition | Professional | Products and Quotes exist to mirror. Pipelines stay P0, because the mirror must not assume one edition |
| Does Fracktal rely on Zoho sharing rules? | No. Everyone sees all | Per-owner visibility in the mirror stays P1 |
| Deal currencies | INR only | Currency conversion in totals moves to P1 |
| "Accounts" or "Companies" in Mirror mode | "Companies" everywhere | No label alias. D95.2 holds. *Amended 2026-10-15: Mirror mode shows the source's own labels (§18.9.1). Native keeps "Companies"* |

### 18.3 The adaptive mirror

**Step 1: discovery.** At connect, and once a day after that, the sync reads
the shape of the customer's Zoho. It reads metadata only, never a record:

| Read | Zoho API | What it gives |
|---|---|---|
| Org | `GET /org` | Edition, home currency, multi-currency, time zone, `domain_name` (for the deep link) |
| Modules | `GET /settings/modules` | Each module, standard or custom, with its labels, `api_supported` and visibility |
| Layouts | `GET /settings/layouts?module=` | Sections and the fields in each section |
| Fields | `GET /settings/fields?module=` | Type, picklist values, lookup target, custom or standard |
| Pipelines | `GET /settings/pipeline?layout_id=` | Each deal pipeline and its stages |
| Users | `GET /users` | The owner map |

The result is one **source profile** for each connection. It is versioned, so
a change in the customer's Zoho shows as a new version.

**Step 2: three mapping layers, in this order.**

1. **Known modules go to our tables, by fixed rules.** Leads, Contacts,
   Accounts, Deals, Notes, Calls, Events and Tasks.
2. **The other modules go to one generic record store.** It holds the
   standard modules that we do not model yet. They are Products, Quotes, Sales
   Orders, Invoices, Vendors, Price Books, Campaigns and Cases. It also covers each
   custom module. A generic record keeps its fields in JSON, described by
   `crm_field_defs`. Its lookups become links. The UI shows a generic list and
   a generic record page for each module. A later slice can give a module its
   own table. The generic store then hands its rows over.
3. **Fields.** A field that maps to one of our columns goes there, by a fixed
   rule. Every other field goes to `custom`, described by `crm_field_defs`.

**Step 3: the AI mapping assistant, for unclear cases only.** It proposes a
mapping where the fixed rules do not decide. Two examples: a custom deal field
that is a product reference, or a custom module that is an install base linked
to Accounts.

- It reads metadata only: module and field names, types, labels and picklist
  values. It never reads a customer record.
- It goes through the Router, so the AI spend is metered.
- Each proposal has a target, a confidence and one sentence of reason.
- A proposal becomes a **mapping rule** only when an admin approves it in
  **CRM settings → Field map**. The sync applies rules and never calls the
  model for a record. So each record maps the same way, and a re-sync gives
  the same result.
- With no approved rule, the data stays in the generic store or in `custom`.
  Nothing is lost while the admin decides.

**Step 4: the app follows the profile.**

- The rail shows the modules that the customer has. A module that the edition
  does not have does not show.
- A deal pipeline picker shows only when the org has more than one pipeline.
- The default sync budget follows the edition's daily API credits, read from
  the profile. The 500-credit default of CRM-Z5 stays as the floor for an
  unknown edition.
- The CRM settings page shows what the mirror leaves out. Examples: a module
  that the API does not support, records skipped, and the Notes that a
  non-admin Zoho user cannot read.

### 18.4 The layout of the CRM

| Rail row | Opens |
|---|---|
| Leads | List, with a list or board switch. The board columns are the Lead Status values |
| Contacts | List |
| Companies | List |
| Deals | List, with a list or board switch. A pipeline picker shows when there are two or more pipelines |
| Activities | Tasks, calls and meetings |
| *A row for each mirrored generic module* | Generic list and record page, for example Products and Quotes |
| Reports | Forecast, funnel, win and loss, owners |
| CRM settings | Setup, Access, Connection, Pipelines and stages, Lead Status, Lost reasons, Fields, Field map, Sync health |

The row "Pipeline" goes. The record page gets **related lists**. A company
shows its contacts and deals. A contact shows its deals. A deal shows its
contacts with their roles.

### 18.5 Tickets

Each migration takes the next free number at build time (R1). Each new table
has the tenant column and FORCE RLS (R5), and an R8 test on a real database.

| Id | What | Priority |
|---|---|---|
| **CRM-Q1** ✅ built 2026-10-12. Built as: migration 247 adds `crm_source_profiles`. A discovery step runs at the first import and once in 24 hours. It reads `GET org`, the modules, the layouts and fields of four modules, and the Deals pipelines. That costs about 11 credits and reads no record. A new profile version is kept only when the hash changes. The org domain, the edition and the tab of each module go into `provider_meta`. The default budget is 10 % of the edition credits, and 500 credits for an unknown edition. `deep_link` is built, and every mirrored record carries `ext_url`. `GET /crm/source-profile` returns no record and no token | Discovery and the source profile. The edition-aware budget. `domain_name` and the deep link ("Open in Zoho") | P0 |
| **CRM-Q2** ✅ built 2026-10-12. Built as: migration 247 adds `crm_pipelines`, `crm_pipeline_stages`, `crm_deals.pipeline_id` and `crm_deal_statuses.forecast_category`. Discovery writes the Zoho pipelines through the mirror bypass. A deal finds its pipeline by id, by name, or the default. A Native org gets one "Sales pipeline" from the seed, and the migration backfills the same for existing orgs. The U5b reset deletes the pipelines. `GET /crm/pipelines` and `?pipeline_id=` serve the UI. An admin renames a pipeline and adds or removes its stages in Native mode only | Deal pipelines: `crm_pipelines`, the stages of each pipeline, `crm_deals.pipeline_id`, and the forecast category | P0 |
| **CRM-Q3** | ✅ built 2026-10-12. The new layout of §18.4: no "Pipeline" row, the list or board switch, the pipeline picker, the Leads board, "CRM settings", and related lists | P0 |
| **CRM-Q4** | ✅ built 2026-10-12. Field definitions in the UI: `GET /crm/fields/{entity}`, custom fields with label, type and order on the record page | P0 |
| **CRM-Q5** ✅ built 2026-10-12. Built as: the Leads read sends `converted=both`. A converted lead keeps its Zoho ids in `custom._converted`, and fills `converted_contact_id`, `converted_organization_id`, `converted_deal_id` and `converted_at`. An id with no local row stays NULL, and `_relink_leads` fills it at the end of each run. A lead cursor from before this slice is read in full once, because an incremental read never returns a lead that did not change. Tasks are the entity `task` (Zoho `Tasks`), read after the notes, calls and meetings. They land in `crm_activities` with `type='task'`, `due_at` from `Due_Date`, `completed_at` for a Completed task, and `Status` and `Priority` in `custom`. A task with no parent record is skipped, because `crm_activities` needs one. The deleted list covers them. Roles: each deal that changed is queued in the cursor row `zoho:deal_roles`, and the step reads `GET /Deals/{id}/Contact_Roles` for each one, at 1 credit. `set_deal_contacts_from_source` writes `(deal_id, contact_id, role)` and removes the rest, except the main contact. The fence names it. The step stops with 20 credits left and keeps the rest queued. Each step reports under its own key of `crm_sync_runs.counts`: `converted_leads`, `tasks` and `deal_contacts`, with `seen`, `upserted`, `deleted`, `unlinked`, `skipped` and `unavailable`. ⚠️ **The new scope `ZohoCRM.modules.tasks.READ` needs a reconnect.** A connection made before this slice must be connected again, and an admin does that in CRM settings. Until then Zoho answers a scope error on Tasks. The engine skips the module, counts it in `tasks.unavailable`, asks again once an hour, and never fails the run. A scope error is not a dead token, so it never sets `needs_reconnect`. Not measured on a live tenant: the exact shape of `Converted_*` on a v2 lead, and `Contact_Role` in the roles answer. Both are read in more than one form Review fixes: migration 249 adds `crm_deal_contacts.ext_source`, and the roles door deletes only rows with `ext_source='zoho'`, so a native link stays. The Leads list, board and export hide a mirrored lead that has `converted_at`, and any lead that has `converted_deal_id`. `include_converted=true` shows them. Any failure to read Tasks skips the module, except a dead token, a spent budget, a throttle and a plain HTTP 401. A plain 401 is a stale token, so it fails the run. A failed roles read is queued again, and dropped after 3 attempts. | Data that the mirror loses: converted leads (`converted=both`), Zoho Tasks, and deal contact roles | P0 |
| **CRM-Q6** | The generic record store and its views. Products and Quotes first, then each custom module | P0 |
| **CRM-Q7** | The AI mapping assistant and CRM settings → Field map | P0 |
| **CRM-Q8** | ✅ built 2026-10-12. Built as: migration 250 adds `crm_views`. The list routes and `GET /crm/pipeline` take `owner` (or `me`), `source`, the created, updated and close date ranges, and `custom.<key>=<value>` or `custom.<key>.in=a,b`. A custom key that `crm_field_defs` does not list gives 422. The export takes the same parameters. `GET`, `POST`, `PATCH` and `DELETE /crm/views` save a view of the filters, sort, columns, layout and pipeline. A view is private to its owner, and only an admin shares it. A view works in Mirror mode. Saved views nest under each entity in the rail, `?view=` opens one, and the column choice moves into the view while one is active. Filters on a board and a list use one filter bar. A multiselect field matches when any chosen option is in its array. In Mirror mode the updated range uses the Zoho modified time, and the created range gives 422 `created_range_mirror`. Follow-up: a mirrored created column, so that a created range works in Mirror mode. This also builds CRM-S2 | P0 |
| **CRM-Q9** | ✅ built 2026-10-12. Sync health: the Zoho count against ours, skipped records, unsupported modules, last error | P0 |
| **CRM-Q14** (was CRM-Q10 until 2026-10-13, when the hotfix "a reconnect never freezes the mirror" took that id) | Layouts and sections on the record page. The move to API v8 with field batches of 50 | P1 |
| **CRM-Q11** | Currency conversion in totals and in the forecast | P1 |
| **CRM-Q12** | Per-owner visibility in the mirror | P1 |
| **CRM-Q13** | Attachments and email metadata. Tags. The Zoho user directory | P1 |
| **CRM-Q15** | ✅ built 2026-10-15 (hotfix). A Zoho account can turn off a core module, such as Accounts or Deals, and keep its data in custom modules. Zoho then answers each record read of that module with HTTP 400 `INVALID_MODULE` (v2) or `NO_PERMISSION` (v8). Measured on a live tenant on 2026-10-15. Before this fix, the run read Accounts first, failed, and mirrored nothing. Now the client raises `SourceModuleUnavailable` for those two codes. The engine skips ANY module that raises it, core or optional, and records the reason `hidden` in the cursor. The run is `ok`, the other modules and the generic modules land, and the connection stays `connected`. The count key of the module gets `unavailable` and `hidden`. The Sync health card then says "Turned off in your Zoho", and not "Connect Zoho again". A skip deletes nothing, and no reconcile runs for the module while it is off. The engine asks again after `UNAVAILABLE_RETRY`, so a module turned on again heals. When a core module comes back, each entity in `DEPENDENTS` is read in full once, through the re-read list of the field rules, so a child that landed with no parent gets its link. That read stamps nothing and deletes nothing. While Deals is off, the contact roles step reads nothing and keeps its queue. A refused deleted list is counted as `hidden`. The cursor keeps `failed`, `retry_from` and `converted_both` while the module is off. Any other failure of a core module still fails the run. Fence: `tests/unit/test_crm_hidden_module_r8.py` (R8) and two client tests in `test_crm_sources_zoho.py` | P0 |
| **CRM-Q16** | ✅ built 2026-10-15. Hold a module, and sync one module on its own. The first import holds a module above 5,000 records and suggests a sync of it on its own. §18.8 | P0 |
| **CRM-Q17a** | Lists and records by fill rank: default columns, empty columns hidden, owner names, Overview and Fields, Zoho labels in Mirror mode. No AI. §18.9 | P0 |
| **CRM-Q17b** | Getting around: the rail group, the first screen, filters, the Columns picker, phone cards, and "Needs you" in Sync health. No AI. §18.9 | P0 |
| **CRM-Q18** | One plan: the versions of the Field map in `crm_mapping_plans`, and `crm_field_rules` stays the live set. CRM-Q18-1 and CRM-Q18-2 are built. §18.9 | P1 |
| **CRM-Q19** | The executor and the 200-record preview. §18.9 | P1 |
| **CRM-Q20** | The mapping pipeline on the decide tier, the suggestion in an empty slot, the panel and Undo. Replaces the CRM-Q7b proposer. §18.9 | P1 |
| **CRM-Q21** | Promote a module into a core entity. §18.9 | P1 |
| **CRM-Q22** | Source changes as suggestions, then a CSV source, then HubSpot. §18.9 | P2 |
| **CRM-Q23** | Link a Zoho activity to a custom-module record, and show it there, in three slices (Q23a, Q23b, Q23c). §18.10 | P0 |
| **CRM-Q24** | 🔨 built 2026-10-16 on `crm-batch-i`, merged (#1111). A short read shows on the Sync health card. §18.10 | P1 |
| **CRM-Q25** | The typed aggregate over every module and field, and its AI tool. §18.11 | P0 |
| **CRM-Q26** | Labels on notes, on the decide tier, in shadow. §18.11 | P1 |
| **CRM-Q27** | 🔨 built 2026-10-16 on `crm-batch-i`, merged (#1111), dark. Search of note text by meaning. §18.11 | P2 |
| **CRM-Q28** | 🔨 built 2026-10-17 in the batch branch `crm-batch-i2` (from `crm-q28-digest`, migration 281), not merged, dark. A weekly digest on the powerful tier. §18.11 | P2 |
| **CRM-Q29** | 🔨 built 2026-10-17 in the batch branch `crm-batch-i2` (from `crm-answer-check`, with two fix rounds), merged as #1116, dark. Fix round 3 merged as #1120. Fix rounds 4 to 7 merged as #1133. Fix round 8 built 2026-10-20 on `crm-check-explain`, PR open, not merged. The CRM assistant never misquotes a number. One number check, shared with CRM-Q28. §18.11 | P0 |
| **CRM-Q30** | 🔨 built 2026-10-17 in the batch branch `crm-batch-i2` (from `crm-founder-evals`), not merged. A founder question set for CRM insights: an eval of the assistant over CRM data. §18.11 | P1 |
| **CRM-Q30b** | 🔨 built 2026-10-17 in the batch branch `crm-batch-i2` (from `crm-founder-evals`), not merged. The read tools say when Zoho holds more records than the connected Zoho user can read. §18.11 | P1 |
| **CRM-Q30c** | 🔨 built 2026-11-22 (task 3868), not merged, dark behind `CRM_MIRROR_AGE_ORGS`. The read tools say how old the Zoho mirror of a module is: held, not available in Zoho, or read 2 hours ago or more. §18.11 | P1 |
| **CRM-Q31** | The CRM catalogue for the AI: the purpose of each module, its key fields by meaning, and its links. Code first, then the decide tier. Q31-1 to Q31-3 merged as #1122, dark. Q31-4 is absorbed into CRM-Q32 (§18.14). §18.13 | P0 |
| **CRM-Q32** | Open questions: the CRM asks the admin each question that Jev could not answer with confidence. Each answer is a fixed fact in the plan, and every app reads it through `org facts`. Ten slices (Q32-1 to Q32-9b). Q32-1 to Q32-6 merged as #1130, dark (2026-10-18). Q32-8, Q32-9a and Q32-9b are specified 2026-10-18, not built. §18.14 | P0 |
| **CRM-Q33** | 🔨 built 2026-10-18 on `crm-q33-answer-first`, not merged, dark behind `CRM_ANSWER_FIRST_ORGS`. Answer first, clarify over time: the figure on the best assumption with a note, one question after it, business rules (migration 283), a WhatsApp answer by number, and the evidence of GST. §18.15 | P0 |
| **CRM-Q20-3** | The overlay reaches the readers: `GET /crm/aggregate` and the AI tools first (Q20-3a), then the overlaid board with an "Unsorted" lane (Q20-3b). §18.13 | P1 |

**Deals board stages built as (2026-10-12).** The owner reported the bug with a screenshot of the Fracktal mirror.

- The sync sets the type of a mirrored stage from its pipeline. A stage that the pipeline calls `won` or `lost` gets that type, also on a row that exists. A stage with no type keeps its row. Before this change, the insert kept an existing row, so Payment Complete and Re-Evaluate stayed `open`.
- Each run applies the types of the latest stored profile before its first Zoho call. So an org gets the fix on its first run after the deploy. The pass runs in Mirror mode only, and it changes no deal row.
- The board header counts the open and ongoing lanes only, as the owner leaderboard does. A won or a lost deal is not in the pipeline.
- `orderLanes` in `lib/board.ts` is the one column order, and it takes the mode. In both modes, open stages come first, then `on_hold` stages, then won stages, then lost stages. In Mirror mode, open stages sort by probability, then by their place in the pipeline, then by the global position. In Native mode, every group sorts by the admin's stage order, the global position. Probability does not change a Native board, because a new Native stage has probability 0 (owner decision, 2026-10-12).
- In Mirror mode the board hides a stage that holds no deal under the current filters. In Native mode it shows that stage, because it is a drop target. The "Empty stages" button in the title bar changes this. The browser keeps the choice for each member.
- A deal can sit in a stage that its pipeline does not list. `GET /crm/pipeline?pipeline_id=` returns that stage as a lane while it holds a deal under every CRM-Q8 filter of the request, `owner=me` included. Each lane carries `pipeline_position`. The board places a held lane by `orderLanes`, so it can sit between listed lanes. The lane counts then add up to the filtered deals of the pipeline.
- No migration and no flag. Fences: `tests/unit/test_crm_pipelines_r8.py`, `tests/unit/test_crm_discovery.py` and `src/app/crm/components/boardStages.test.ts`.

**CRM-Q9 built as (2026-10-12).**

- `GET /crm/sync/health` is read only and needs an admin. It sits behind `CRM_MIRROR` and adds no migration. It returns `last_run`, `last_success_at`, `next_run_at`, `entities`, `modules`, `history` (10 runs) and `credits`. The error is a short code. It holds no token and no record.
- Each entity row holds `zoho_count` (the last estimate), `ours` (rows with `ext_source = zoho`) and the count keys of the last run. A key in the counts that the route does not know passes through, so a new entity needs no change here. `ours` is null for a key with no local table.
- `credits.budget_24h` comes from `engine.daily_budget`, and `used_24h` from `runs.credits_used_24h`. The engine is not changed. `runs.recent` is new.
- The Sync health card shows in Mirror mode for an admin. It shows the status line, a table by entity with a difference badge, an Unavailable chip with "Connect Zoho again to allow this module", the modules in the Zoho account, a credits bar, the last 10 runs and Sync now. It polls every 3 s while a run is running.
- Fences: `tests/unit/test_crm_sync_health_r8.py` and `src/app/crm/components/crmQ9.test.ts`.

**CRM-Q4 built as (2026-10-12).**

- `GET /crm/fields/{entity}` serves leads, contacts, organizations and deals. It maps them to the `crm_field_defs.entity` values `lead`, `contact`, `company` and `deal`. Any member that the CRM access rule admits may read it. An unknown entity gives 422. It returns `key`, `label`, `type`, `options`, `position`, `visible`, `source` and `api_name`, in the order of `position`. It adds no write route and no migration. Fences: `tests/unit/test_crm_fields.py` and `tests/unit/test_crm_fields_r8.py`.
- The record page draws each custom field from its definition: the label, the order, and only visible fields. The rules for each type are in `src/app/crm/lib/fields.ts`. A key with no definition keeps its humanised key. In Mirror mode the fields stay read only.
- A URL becomes a link only for an http or https address, with `rel="noopener noreferrer"`. Any other value stays text.
- The Fields card on CRM settings lists the fields of each entity. It says "Fields come from Zoho. Edit fields in Zoho." in Mirror mode and "Field editing comes later." in Native mode. CRM-C4 (§20.7) builds the editor. CRM-C4c draws the studio in its place for an admin of a Native org with the flag on. It supersedes CRM-S6.
- Each list has a Columns control. A member picks up to 5 custom fields. The browser keeps the choice for each entity in local storage. While a saved view is active, the view holds the choice (CRM-Q8).

**CRM-Q3 built as (2026-10-12).**

- The rail reads Leads, Contacts, Companies, Deals, Reports and CRM settings. It has no Activities row, because no Activities view exists yet.
- `?tab=pipeline` and `?tab=board` open Deals as a board. `?tab=settings` opens CRM settings. Deals opens as a board, and `?layout=list` shows the list.
- Deals and Leads have a list or board switch in the title bar. The Leads board has one column for each Lead Status. A card does not drag in Mirror mode or with an `ext_source`.
- In Mirror mode no card drags, including a native card (§18.4).
- The pipeline picker shows for two pipelines or more. It needs `GET /crm/pipelines` from CRM-Q2. A 404 gives one implicit pipeline and no picker. The browser keeps the last choice.
- The record page shows related lists. The list routes take `?company_id=` for contacts and deals, and `?contact_id=` for deals. A filter on another entity gives 422. Fence: `tests/unit/test_crm_related_r8.py`.
- CRM settings is one page of cards in this order: Setup, Access, Connection, Pipelines and stages, Lead Status, Lost reasons, Fields, Sync health. Fields and Sync health no longer say "Coming soon" (CRM-Q4 and CRM-Q9).
- §18.6: an error boundary wraps the CRM views. It shows "Something went wrong on this page. Reload to get the newest version." The Access card reads the group list only for the rule "groups".
- The UI does not yet call the CRM-Q2 routes that rename a pipeline or add and remove its stages. So a second pipeline shows its stages read-only.

The earlier native gaps of §6 (CRM-S1 to CRM-S12) and the insights of §9 keep
their own rows. CRM-Q8 builds the saved views of CRM-S2.

### 18.6 The settings page that did not open

The owner saw the CRM stop when they opened Pipeline settings on 2026-10-11. A
local run of the same code, in a production build, did not reproduce it. The
gateway logged no error and no request for the groups list. The most likely
cause is a browser tab that stayed open across several deploys and held old
script files. CRM-Q3 replaces that view. If it happens again, capture the
browser console and the network tab.

### 18.7 CRM-Q6 and CRM-Q7: the build contract (2026-10-12)

The §18.5 rows for CRM-Q6 and CRM-Q7 are one line each. The spec audit of
2026-10-12 found no data shape, no "done when", no fence and no gate. This
section is that contract. It splits the two tickets into four slices.

| Slice | Gate | Builds | Waits for |
|---|---|---|---|
| **CRM-Q6a** ✅ built 2026-10-12 | AGENT-SAFE | The generic record store, its door, discovery of the other modules, the new scopes, and the sync. No UI and no new route | CRM-Q5 merged |
| **CRM-Q6b** ✅ built 2026-10-12 | AGENT-SAFE | The read-only routes, the rail rows and the generic record page | CRM-Q6a merged. Start it after CRM-Q8 merges too, because both edit `CrmRail.tsx` and `page.tsx`. That is a merge order, not a contract |
| **CRM-Q7a** ✅ built 2026-10-12 | AGENT-SAFE | The rule table, the Field map card, approve and reject, and the sync that applies approved rules. No model call | CRM-Q6a merged |
| **CRM-Q7b** ✅ built 2026-10-14 | AGENT-SAFE | The proposer: one routed model call over metadata | CRM-Q7a merged |

The new Zoho consent is the owner's act (§12). The build is not. Each slice
takes the next free migration number at build time (R1).

#### CRM-Q6a: the generic record store (✅ built 2026-10-12)

**The table.** `crm_module_records` holds one row for each record of a module
that has no table of its own.

| Column | Type | Note |
|---|---|---|
| `id` | UUID PK | |
| `organization_id` | UUID NOT NULL | Inline `REFERENCES organization (id) ON DELETE CASCADE`, the shape of migration 247 |
| `module` | TEXT NOT NULL | The provider's module API name, for example `Products` or `Install_Base` |
| `ext_source` | TEXT NOT NULL | `zoho` |
| `ext_id` | TEXT NOT NULL | The provider's record id |
| `name` | TEXT | The value of the field that has `display_field: true` in the module's field definitions. With no such field, `name` is NULL |
| `owner_email` | TEXT | The owner, mapped the way `map_record` maps it for the known modules |
| `fields` | JSONB NOT NULL DEFAULT `'{}'` | Each field value, keyed the way `custom` is keyed |
| `ext_url` | TEXT | The deep link (CRM-Q1) |
| `ext_created_at`, `ext_modified_at` | TIMESTAMPTZ | The provider's times |
| `created_at`, `updated_at` | TIMESTAMPTZ NOT NULL DEFAULT `now()` | |

- `UNIQUE (organization_id, ext_source, module, ext_id)`, and an index on
  `(organization_id, module, ext_modified_at DESC)`.
- FORCE ROW LEVEL SECURITY, with a policy that has USING and WITH CHECK, the
  shape of migration 243.
- The table joins `test_tenancy_boundary.py`, `test_tenant_coverage.py`, the
  org purge list, and the four generated tenancy files.
- No native writer exists. Only the sync writes this table.

**The field definitions.** Discovery writes the fields of each module into
`crm_field_defs` with `entity = 'module:<ApiName>'`, for example
`module:Products`. The four known entities keep `lead`, `contact`, `company`
and `deal`. `crm_field_defs.entity` is free text, so this needs no schema
change.

**Lookups.** A lookup value stays in `fields` as Zoho sends it, `{id, name}`.
The field definition names its target module. CRM-Q6b resolves the link when
it reads the record. CRM-Q6a adds no link table.

**Which modules.** Discovery already reads `GET /settings/modules`. The sync
mirrors a module when all of these are true:

- `api_supported` is true.
- `generated_type` is `default` or `custom`. A `linking` module and a subform
  are never mirrored.
- The module is not one of the known modules of §18.3 step 2.
- The module is one of the ten standard modules below, or its
  `generated_type` is `custom`. No other module is mirrored.
- The connection has the module's read scope.

Discovery sets `mirrored: true` on the row of each selected module in the
profile. Today `_module_rows` in `mapping.py` sets it from `MIRRORED_MODULES`
only, so CRM-Q6a widens that rule.

The order is `Products`, `Quotes`, `Sales_Orders`, `Purchase_Orders`,
`Invoices`, `Vendors`, `Price_Books`, `Cases`, `Solutions` and `Campaigns`. The custom modules
follow, in alphabetical order. The sync mirrors 25 modules at most. Sync health
lists each other module as "not mirrored".

**The scopes.** CRM-Q6a adds one read scope for each standard module above to
`ZOHO_READ_SCOPES` (`routes/crm/connection.py`). The name is
`ZohoCRM.modules.<api_name>.READ`, with the API name in lower case and with no
underscore. An example is `ZohoCRM.modules.salesorders.READ`. A custom module
uses `ZohoCRM.modules.custom.READ`.

⚠️ Before the build, check each scope name against Zoho's published scope
list. Zoho refuses the WHOLE consent for one unknown scope, and then no org can
connect.

**The door.** Add `upsert_module_records_from_source` and
`delete_module_records_from_source` to `routes/crm/core.py`, beside
`upsert_from_source`.

- Both names join `NAMES` in `tests/unit/test_crm_upsert_from_source_fence.py`.
- `crm_module_records` joins `_TABLES` in `tests/unit/test_crm_mirror_readonly.py`.
- The door sets no `zoho_id`, because the generic table has no such column.

**The sync.**

- Each module has its own cursor row, `zoho:module:<ApiName>`.
- The read is the same incremental read on `Modified_Time`, with the same
  deleted list.
- The modules run after the known entities and after the CRM-Q5 steps.
- The step stops with 20 credits left, as the roles step does. The next run
  continues, so a large first import spans runs.
- A scope error, a 400 or a 500 on one module marks that module unavailable,
  with the CRM-Q5 rule. A plain HTTP 401 still fails the run.
- Each module reports under its own key, `module:<ApiName>`, in
  `crm_sync_runs.counts`.
- The estimate also counts each mirrored module under `module:<ApiName>`,
  because Sync health reads `zoho_count` from the estimate.
- Sync health computes `ours` for each module key from `crm_module_records`.

**Done when.** One R8 suite, `tests/unit/test_crm_module_records_r8.py`, shows
each of these on a real database:

1. A fake Zoho has 2 Products and 1 record of a custom module `Install_Base`.
   After a sync, `crm_module_records` holds 3 rows, keyed by
   `(org, 'zoho', module, ext_id)`.
2. `crm_field_defs` holds the fields under `module:Products` and
   `module:Install_Base`.
3. A second sync with no change adds no row.
4. A changed Zoho record updates `fields` and `ext_modified_at`. A deleted
   record goes.
5. Org B reads none of org A's rows through the app role.
6. A scope error on one module marks only that module unavailable. The other
   modules sync, and the run status is `ok`.
7. A linking module and a subform never get a row.
8. A run that stops at the reserve continues in the next run, with no
   duplicate row.
9. `GET /crm/sync/health` lists each module with `zoho_count` and `ours`.

**Built as (2026-10-12).**

- Migration 251 adds `crm_module_records`, with the tenant key, FORCE row
  level security and one policy with USING and WITH CHECK.
- Discovery marks a generic module `mirrored` only when the connection holds
  its read scope. A module that waits for its scope keeps `scope` in the
  profile. The sync counts it as unavailable and makes no call for it.
- Discovery reads the fields of each mirrored module, at 1 credit each. It
  writes them to `crm_field_defs` as `module:<ApiName>`. A lookup keeps its
  target in `options` as `{"lookup_module": ...}`. The profile keeps the
  `display_field` of each module.
- The sync reads each module after the CRM-Q5 steps, with the cursor
  `zoho:module:<ApiName>` and the deleted list. The deleted list of a module
  starts before its first read.
- The reconcile never walks a generic module. Until task 3870 its deletes
  came from the deleted list only. Since task 3870, the weekly full read is
  also its delete walk (below), behind the same flag.
- A module that hides `Modified_Time` is read again in full once in each
  `RECONCILE_EVERY`. The door skips an unchanged record, so that read writes
  nothing.
- **The weekly full read (task 3869, built 2026-11-22, dark behind
  `CRM_MODULE_REREAD_ORGS`, default empty).** Zoho can change a status, or
  rename a pick-list value, and keep `Modified_Time`. An incremental read
  never lists such a record, so the mirror kept the old value for ever (task
  3729, causes 3 and 4). For a listed org, `engine._module_reread` is still
  the one rule of a full read of a generic module, and `_weekly_reread`
  widens it. A module that a cursor reads (not by offset) is read in full
  when its last full read (`last_reconciled_at`, which the first import and
  each full read set) is 7 days old or more (`MODULE_REREAD_EVERY`). The
  read uses the full-read path of the changed pass, so `MODULES_RESERVE` and
  the run budget stop it page by page. The next run goes on from its cursor
  with the mark `reread`. A read in progress goes on as the read that it is,
  so no second full read starts. A held key is never read in full, also in
  an "on its own" run. An offset-paged module keeps its 24 h rule.
- **A weekly read that fails (task 3869, review F1 and F5).** An error that is
  not fatal keeps the place of the read: the next try goes on at the page
  that failed, with the mark `reread`, after `UNAVAILABLE_RETRY`. The state
  counts the failures in a row (`reread_failures`), and a page that lands
  begins the count again. A tie that is too wide counts too. At
  `REREAD_MAX_FAILURES` (3) the read ends: the progress goes,
  `last_reconciled_at` becomes now, so the module is not due for 7 days, and
  it leaves the label list. One log line, `crm.sync.module_reread_ended`.
  The read of changes goes on from its cursor. A weekly read in progress
  stops when the flag goes off or the key is held, and the read of changes
  goes on from the cursor. A stopped read of an offset-paged module keeps
  its rule. Every other read keeps the failure rule of before.
- **Known limits of the weekly read (review F3 and F4).** The first flip
  of the flag makes each generic module due at once. The reserve and the
  budget pace the reads, but the full read of an early module can delay
  the reads of changes of the later modules for a run or more. The final
  sync of the switch (CRM-Z10b) reads a module whose weekly read is due in
  full, and a stopped weekly read starts again from page 1 there. So the
  switch can wait for a full read.
- **The pick-list drift check (task 3869, same flag).** After discovery
  stores the profile, `engine._check_label_drift` takes the field rows that
  it read now. For each select field of a mirrored generic module, one
  statement (`_LABEL_DRIFT_SQL`) reads the DISTINCT stored values that no
  current option label lists, at most `LABEL_DRIFT_CAP` (50), in a tenant
  session under a LOCAL `statement_timeout` of 5 s. A v2 record carries the
  label of a value, so the label is the test. A missing value queues ONE
  full read: the module joins the label list of task 1096
  (`LABEL_REREAD_KEY` in the rules cursor row), and `_weekly_reread` reads
  it at once. The last page of any full read takes the module off the list.
  The rules row keeps a hash of each missing value (`LABEL_DRIFT_KEY`, no
  Zoho text). Only a value with no stored hash queues a read, so a value
  that a full read cannot repair costs no second read. The check skips a
  module that is held, that is still in its first import, or that has a
  read in progress. After a refused discovery the check does nothing, and a
  module whose fields Zoho refused is not checked. A failed statement, or
  any other error of the check, queues nothing and never fails the run.
  Fences: `tests/unit/test_crm_module_reread.py` (hermetic) and
  `tests/unit/test_crm_label_drift_r8.py` (R8, `_LABEL_DRIFT_SQL` on
  Postgres). The R8 file ran on a real database (3 passed, 2026-11-23).
- **The delete walk of a generic module (task 3870, built 2026-11-22, same
  flag).** Zoho lists a delete for 60 days only, and a refused read of the
  deleted list only logs. So a record that Zoho deleted could stay in the
  mirror for ever. The chat then said "Draft" for an invoice that Zoho no
  longer held (task 3729, cause 1). Now the weekly full read is also a walk
  (`engine._SeenWalk`). It reads no page of its own. It spends 1 credit, for
  the Zoho count at its start, and the credits of the check before a delete.
  - Migration 525 adds `crm_module_records.ext_seen_at`, nullable, with no
    default and no backfill. NULL means that no complete read listed the
    record yet.
  - Each page of a weekly read stamps the records that it lists with the
    start of the read, in the transaction of the page
    (`core.mark_module_records_seen_from_source`). The stamp writes no other
    column, so `updated_at` stays. The cursor keeps the walk of a read that
    runs over several runs: its start, the records it listed and its start
    count (`seen_start`, `seen_count`, `seen_known`).
  - Only the last page of a complete weekly read decides a delete, with
    `_drop_stale`, the one rule of the core walk. A row goes when its stamp
    is older than `seen_prev`, the start of the last complete walk whose
    check passed. So a row goes after two complete reads in a row missed it,
    never after one. A row that a read lists again loses its strike. A row
    with no stamp counts by its `created_at`, as in the core walk. Only a
    complete walk writes `seen_prev`, so the first walk can only strike.
  - **The count of the walk (owner choice, 2026-11-28: count at walk
    start).** Each walk reads its own Zoho count before its first page,
    through `_safe_count`, as the core walk does (`_start_seen_walk`). The
    cursor keeps that count in `seen_known`, so a walk that pauses at the
    reserve, or that a hold skips, ends with the count of its start. The
    count of `_module_estimate` is for Sync health only. The walk never
    reads it. Two earlier rules took that stored count, and both failed
    review.
  - A failed count, or one that Zoho does not give, is null in `seen_known`.
    The walk goes on, stamps its rows, and refuses at its end with
    `count_unknown`. A later good count does not save it. A cursor of a walk
    in progress with no `seen_known` also refuses, so it fails closed.
  - The count is 1 credit, and the first page must follow it. So a walk
    starts only when the run holds more than 1 credit above `MODULES_RESERVE`,
    by its own budget and by the count that Zoho reports above its floor.
    Else the read does not start: no count, no page, and the cursor stays.
    The next run that reaches the module starts the walk and counts then. So
    a module that the step reaches only after a long walk of another module
    still counts at its own start. A walk never takes an old count.
  - A walk that cannot be a strike counts nothing: the final sync of the
    switch, a gate that is shut, and a walk less than `MODULE_WALK_GAP`
    after the last complete walk. A walk that starts again gets a new start
    and a new count. That is a read that the flag stopped, or one that ended
    after 3 failures. With the flag off the read is the read of before task
    3870, and it makes no extra Zoho call.
  - The guards of the core walk refuse each delete of a walk in four cases.
    The start count is unknown. The read listed nothing while rows exist.
    The read listed fewer records than the start count. The delete is more
    than 20 % of more than 10 rows, and since task 6467 only a record that
    Zoho confirms gone counts there. That last guard refuses each delete that
    the guard of the task refuses (more than 20 % and more than 25 rows),
    and more. A refusal deletes nothing, keeps `seen_prev`, sets
    `delete_kept` in the counts of the run and logs one line of counts. A
    module key keeps no `refused` count, and its refusal never sets
    `walk_short`, so the switch does not wait for it.
  - A read that stops deletes nothing. It stops at the reserve, on an error
    or on a tie that is too wide. The next run goes on with the same walk.
    A read that meets a record with no `Modified_Time` deletes nothing. A
    read of changes, a first import and the 24 h read of an offset-paged
    module stamp nothing and delete nothing. So does a weekly read in
    progress from before task 3870. A held module and an org off the flag
    get no walk. The final sync of the switch (CRM-Z10b) stamps rows but
    deletes nothing, because no read of Zoho follows it to repair a wrong
    delete. A weekly read that fails 3 times ends with no delete, and the
    strikes start again. They start again too when a read marks the module
    unavailable, as in the core walk. Two walks less than 24 hours apart
    (`MODULE_WALK_GAP`) are one strike. So a label read minutes after a
    weekly read cannot be strike two.
    Task 4254: the 24 hours run from the END of the last passing walk to the
    start of the next. The reserve can pace one walk over days. The cursor
    keeps that end in `seen_prev_end`. A cursor from before has no end, so the
    walk takes `last_reconciled_at`, the end of the last full read. That time
    is the same or later, so it can only delay a strike.
  - **The check before a delete (task 4254, core walk and generic walk).**
    Zoho's v2 "Get Records" page says that `approved` defaults to `true`, "get
    only approved records". So the list hides a Quote that an edit sent back
    into approval, and two walks miss it. Now `engine._confirmed_gone` reads
    each stale id before the last page lands: `list_by_ids(any_state=True)`,
    which sends `approved=both`, and `converted=both` for a lead. It costs 1
    credit for each 100 stale ids. An id that Zoho returns is not deleted, and
    the read writes nothing to the mirror.
    - The list and the count send no `approved`, as before. The list decides
      what the mirror imports. The page of the count was not found, so nobody
      knows whether the count takes the parameter. One rule for the list and
      another for the count could hide a short read.
    - Zoho refuses the read, or the budget ends: the walk refuses with
      `unconfirmed`, deletes nothing and keeps `seen_prev`. An answer with no
      list of records is a refusal too, never an empty answer.
    - The check never spends `MODULES_RESERVE`. The walk then pauses before
      its last page, and the next run reads that page again. A run that read
      no earlier page of the walk made no progress, so its pause counts
      (`seen_pauses` in the cursor, task 6467). After 3 of them
      (`SEEN_MAX_PAUSES`) the walk refuses, so it never waits for ever. Before,
      such a run refused at once and the walk waited a week. An org at the
      reserve could lose it each week. The last page lands only when the walk
      ends, so its changes wait too.
    - ⚠️ Not proved: no Zoho test org exists here. The tests use a fake Zoho
      that follows the documented default. If Zoho ignores `approved` on a
      read with `ids`, the walk deletes as it did before.
  - **The 20 % guard and the check (task 6467, core walk and generic walk).**
    Before, the guard counted each stale row and ran before the check. With 3
    of 12 Quotes in an approval process, each walk refused, and a Quote that
    Zoho deleted stayed for ever. Now Zoho answers first, and the guard counts
    the rows that are gone. ⚠️ So a walk with more than 20 % stale rows can
    now delete, but never more than 20 % of the rows. When more than 20 % of
    the rows are stale, three more rules apply. Each one refuses with
    `large_delete` and deletes nothing.
    - The check takes at most 10 calls (`WALK_CHECK_MAX_CALLS`), so 990 stale
      ids. A larger set makes no call. A set of 20 % or less keeps no cap, as
      before. The budget and the reserve bound it.
    - Each call also asks for one control record, which the last page of this
      walk listed. An answer that lacks it proves nothing. So an empty or a
      cut answer cannot let a part of the rows go under the 20 %.
    - The calls stop when more than 20 % of the rows are gone.
    - `list_by_ids(any_state=True)` also refuses an answer that lacks a record
      and says `more_records`.
    - Not proved: an answer that holds the control and leaves out a record
      that Zoho still has. The guard then limits the loss to 20 % of the rows.
    - The core walk has no reserve and no pause. A run that spends its budget
      at the check refuses, and the next daily walk asks again. The walk of
      Salesforce makes no check at its source, so nothing changed there.
  - The delete goes through `core.delete_module_records_from_source`, the
    door of the deleted list. So the activities of a record go by the same
    cascade (migration 275). The walk names the org in each statement, also
    in the delete, beside the policy. A log line names the module and the
    counts, never a record.
  - Known limits. An offset-paged module still takes its deletes from the
    deleted list only. When Zoho counts records that the user who connected
    cannot see, each walk reads fewer than the count and refuses. When Zoho
    deletes a record after the start count and before the walk reads its
    page, that walk reads fewer than the count and refuses. The delete then
    waits a week. The `short_by` of a generic module still takes the count
    of `_module_estimate`.
  - Fences: `tests/unit/test_crm_module_delete_walk.py` (hermetic, and a
    static check of migration 525) and
    `tests/unit/test_crm_module_delete_walk_r8.py` (R8). The R8 file ran on
    a real database on 2026-11-28: 7 passed, 0 skipped.
- After its first import, a module reads its changed list at most once an hour
  (`MODULE_READ_EVERY`), the same cadence as the deleted lists. During its first
  import it reads on each run, within the reserve.
- Discovery is due when the connection's scope set differs from
  `profile.scope_set`. The module step also checks the connection's scopes at
  run time. So the next run after a new consent mirrors the modules.
- Discovery stops reading module fields at the reserve. A module that still
  waits for its fields is not read, and discovery is due again after an hour.
- The sync reads the count of each module once in 24 hours. The cursor row
  `zoho:module_counts` keeps it, so an incremental run also reports
  `zoho_count`. A failed count keeps its time too.
- The U5b reset counts and deletes `crm_module_records`.
- The two doors are `upsert_module_records_from_source` and
  `delete_module_records_from_source`. A replay that changes nothing writes
  nothing.
- The profile now marks Tasks as a known module, so Sync health shows Tasks
  as mirrored.
- ⚠️ The eleven new scopes need a new consent (§12). Until the owner connects
  Zoho again, each module shows as unavailable and the run stays `ok`.
- Fences: `tests/unit/test_crm_module_records_r8.py`,
  `tests/unit/test_crm_module_records.py`,
  `tests/unit/test_crm_upsert_from_source_fence.py` and
  `tests/unit/test_crm_mirror_readonly.py`.

#### CRM-Q6b: the views (✅ built 2026-10-12)

- `GET /crm/modules` returns the mirrored generic modules of the latest
  profile: `api_name`, the plural label, and the row count. A Native org gets
  an empty list.
- `GET /crm/modules/{module}/records` takes `q` (on `name`), `sort` and the
  page params of the other lists. A module that the profile does not mirror
  gives 404.
- `GET /crm/modules/{module}/records/{id}` returns one record. Its fields use
  the CRM-Q4 rules from `crm_field_defs`.
- A lookup becomes a link:
  - to the record page of a known record, when the target is a known module.
  - to the generic record page, when the target module is mirrored.
  - otherwise, to plain text.
- "Open in Zoho" uses `ext_url`. Every route is read only, and the routes use
  the CRM access rule.
- The rail shows one row for each module, in the profile order, under the
  known modules (§18.4). The group does not show when the org has no module.
- The routes go in a new file, `routes/crm/modules.py`.

**Done when.**

- `tests/unit/test_crm_modules_routes_r8.py` shows the org isolation, the 404
  for an unknown module, the empty list for a Native org, and the lookup links.
- A vitest file shows that the rail rows follow the profile.
- The look gate of CLAUDE.md §4 passes: light mode, compact density, a changed
  accent, and the neighbouring Deals list.

**Built as (2026-10-12).**

- `routes/crm/modules.py` holds the three routes on the CRM router. They read
  only, and the slice adds no migration.
- `mirrored_modules` reads the latest profile in the bound tenant. It keeps
  each module with `generic` and `mirrored` true, in the order of
  `generic_modules`. Native mode or no profile gives an empty list.
- Each route checks the module name against that set before it reads a
  record. An unknown name gives 404 `unknown_module`. The name reaches SQL only
  as a bound parameter.
- The list uses `core.list_contract`, with `q` on `name`. The sorts are `name`,
  `owner_email`, `ext_modified_at` and `ext_created_at`. The list also returns
  `field_defs`, so the Columns control can offer the fields of the module.
- The record route returns the record, its field definitions and `links`. A
  lookup links to a known record or to a mirrored generic record, through
  `ext_id`. Any other lookup gets no link, and the page shows it as text.
- The rail shows one row for each module after Deals and before Reports, with
  its count. An org with no module gets no row.
- `?tab=module&module=<ApiName>` opens a list, and `?mrec=<ApiName>:<id>` opens
  a record with its `?rtab=`. A known record and a generic record never open
  together.
- The list is `RecordList` with `MODULE_COLUMNS`, the CRM-X1 search box
  (`FilterBar.tsx` exports `SearchBox`) and the CRM-X1 "Load more". The rows
  of a module are not in the CRM store, so `ModuleList.tsx` holds the paging
  state. It keeps the rules of the store: `appendPage`, a short page ends the
  list, and the newest request wins.
- `RecordShell.tsx` holds the card, the header facts and the tab bar. D181 replaced the drawer with the shared frame (`one_record_card.md`).
  `RecordSheet` and `ModuleRecordSheet` both use it, so the two record pages
  have one look.
- Fences: `tests/unit/test_crm_modules_routes_r8.py` and
  `src/app/crm/components/crmQ6b.test.ts`, red first. A visual check passed
  in light mode, at compact density, under a violet accent and at 390 px,
  beside the Deals list.

#### CRM-Q7a: the rule table and the Field map (✅ built 2026-10-12)

**The table.** `crm_field_rules` holds one row for each field of a known
entity that an admin decided, or that the assistant proposed.

| Column | Type | Note |
|---|---|---|
| `id` | UUID PK | |
| `organization_id` | UUID NOT NULL | Inline `REFERENCES organization (id) ON DELETE CASCADE` |
| `ext_source` | TEXT NOT NULL | `zoho` |
| `entity` | TEXT NOT NULL | `lead`, `contact`, `company` or `deal` |
| `field_api_name` | TEXT NOT NULL | The provider's field API name |
| `field_type` | TEXT NOT NULL | The `crm_field_defs.type` word when the rule was made, for example `select` |
| `profile_version` | INT NOT NULL | The `crm_source_profiles.version` that the rule was made from |
| `target_column` | TEXT | The column the value goes to |
| `status` | TEXT NOT NULL | `proposed`, `approved`, `rejected` or `stale` |
| `proposed_by` | TEXT NOT NULL | `ai` or `admin` |
| `confidence` | NUMERIC | 0 to 1. Only for `ai` |
| `reason` | TEXT | One sentence, 140 characters at most |
| `decided_by`, `decided_at` | TEXT, TIMESTAMPTZ | The admin who approved or rejected it |
| `created_at`, `updated_at` | TIMESTAMPTZ NOT NULL DEFAULT `now()` | |

`UNIQUE (organization_id, ext_source, entity, field_api_name)`. FORCE ROW LEVEL
SECURITY, as for `crm_module_records`. CRM-Q7 covers the four known entities
only. A generic module keeps every field in `fields`.

Only one rule for each `(organization_id, entity, target_column)` can be
`approved`. A partial unique index on `status = 'approved'` holds this. A
second approve gives 409.

**The legal targets.** `FIELD_RULE_TARGETS` in `crm_sources/zoho/mapping.py`
holds exactly the columns of the two tables below, and no other column.

The first kind is a **free column**, which the fixed map never writes:

| Entity | Column | Type |
|---|---|---|
| company | `linkedin_url` | TEXT |
| contact | `linkedin_url` | TEXT |
| lead | `lost_note` | TEXT |
| deal | `lost_note` | TEXT |

The second kind is a **fixed column that the org leaves empty**. The fixed map
fills each one from one standard Zoho field, shown in brackets. Zoho does not
let an org delete a standard field. An org that does not use one takes it off
every layout, so no user can fill it in.

- Discovery already reads the layouts of the four known modules. It stores
  `layout_fields` in the profile: for each entity, the field API names that
  are on at least one active layout.
- A rule may target a fixed column only when the column's standard field is
  not in `layout_fields`. `crm_field_defs` cannot answer this, because
  `map_field_def` writes no row for a standard field.
- The rule fills the column only where the fixed map gives NULL. So a rule
  never overwrites a value that came from the standard field, and no old value
  is lost.

| Entity | Column (standard Zoho field) | Type |
|---|---|---|
| company | `website` (Website), `industry` (Industry), `phone` (Phone), `email` (Email), `description` (Description) | TEXT |
| company | `no_of_employees` (Employees) | INT |
| company | `annual_revenue` (Annual_Revenue) | NUMERIC |
| contact | `email` (Email), `phone` (Phone), `mobile` (Mobile), `title` (Title), `description` (Description) | TEXT |
| lead | `website` (Website), `industry` (Industry), `email` (Email), `phone` (Phone), `mobile` (Mobile), `lead_source` (Lead_Source), `organization_name` (Company), `description` (Description) | TEXT |
| lead | `no_of_employees` (No_of_Employees) | INT |
| lead | `annual_revenue` (Annual_Revenue) | NUMERIC |
| deal | `next_step` (Next_Step), `description` (Description) | TEXT |
| deal | `expected_close_date` (Closing_Date) | DATE |
| deal | `probability` (Probability) | SMALLINT, coerced with `integer(value, _SMALLINT_CEILING)` |

A rule is legal only when the `field_type` agrees with the column type:

| `field_type` | Column type |
|---|---|
| `text`, `textarea`, `email`, `phone`, `url`, `select` | TEXT |
| `number`, `currency` | NUMERIC or INT |
| `date` | DATE |
| `datetime` | TIMESTAMPTZ |
| `multiselect`, `lookup` | None. A rule cannot target a column |

The routes refuse any other rule with 422.

**The Field map card.** It is in CRM settings, for an admin, in Mirror mode
only.

- It lists, for each entity, the fields that go to `custom` today.
- It shows each proposal with its target, its confidence and its reason.
- An admin can approve or reject a proposal. An admin can also pick a target
  by hand, which makes a rule with `proposed_by = 'admin'`.
- Routes: `GET /crm/field-rules?entity=`, `POST /crm/field-rules` and
  `PATCH /crm/field-rules/{id}`. Only an admin calls them.

**What an approved rule does.**

- The sync's `map_record` applies each approved rule after the fixed rules.
  The value also stays in `custom`, so a later reject loses nothing.
- The routes write no CRM record. Approve and reject only set `status`.
- The next sync run, in `gateway/crm_sync/`, does the backfill before it reads
  Zoho. It copies `custom ->> field_api_name` into the column, only on the
  mirrored rows where the column is NULL, in batches of 500. It reads no Zoho
  data, so it costs no credit. The backfill goes through a new door,
  `apply_field_rule_from_source`, in `routes/crm/core.py`. Its name joins
  `NAMES` in `tests/unit/test_crm_upsert_from_source_fence.py`.
- An approved rule can be rejected, or it can go `stale`. Then the next run
  reads that entity in full once, as CRM-Q5 does for an old lead cursor. Each
  row then gets the fixed map's value again. A full read costs about 1 credit
  for each 200 records. The read uses its own mark in the cursor state, and it
  stamps nothing and deletes nothing.
- A full read cannot restore a free column, because the fixed map never writes
  it. A reject or a stale rule on a free column has its own step. The next run
  sets that column to NULL on the mirrored rows, through
  `apply_field_rule_from_source`.
- `map_record` and the backfill coerce each value with the helpers of
  `mapping.py`: `text_value`, `number`, `integer`, `day` and `instant`. A value
  that does not coerce writes NULL.

**When the profile changes.** Discovery checks each approved rule against the
new profile version. A rule goes `stale` in three cases:

- its field is gone.
- the new `field_type` disagrees with the target.
- its target is a fixed column, and the standard field of that column is back
  in `layout_fields`.

The sync stops applying a stale rule. The Field map shows it, and an admin
decides again.

**Done when.** `tests/unit/test_crm_field_rules_r8.py` shows each of these:

1. An approved rule makes the next sync write the column.
2. The next run after the approval backfills the existing rows, with no Zoho
   call. A value that does not coerce gives NULL, and the run still succeeds.
3. A rule on a fixed column whose standard field is in `layout_fields` gives
   422. A type mismatch gives 422. A rule on the same column, with the standard
   field off every layout, is legal.
4. A member who is not an admin gets 403.
5. Org B sees none of org A's rules.
6. A type change in the profile makes the rule `stale`, and the sync stops
   applying it.
7. Two syncs of the same data give the same rows.
8. A record whose standard field holds a value keeps that value. The rule
   fills only the NULL rows.
9. A reject makes the next run read the entity in full once. Each row then
   holds the fixed map's value again, and the value stays in `custom`.
10. A reject of a rule on a free column sets that column to NULL.
11. A second approved rule for the same target column gives 409.

**Built as (2026-10-12).**

- Migration 253 adds `crm_field_rules`, with the tenant key, FORCE row level
  security and one policy with USING and WITH CHECK. A partial unique index
  keeps one approved rule for each target column.
- `FIELD_RULE_TARGETS` in `mapping.py` holds the two tables above and no other
  column. `rule_problem` is the one check of a rule. The routes and the sync
  both use it.
- The profile gains two keys from the reads that discovery already makes.
  `layout_fields` holds the fields on an active layout. `custom_field_types`
  holds the type of each field that goes to `custom`. A profile with no
  `layout_fields` makes discovery due at once.
- Discovery makes an approved rule stale from those two keys. An entity that
  discovery could not read keeps the status of its rules.
- `POST /crm/field-rules` is the pick by hand. It writes an approved rule with
  `proposed_by = 'admin'`. It refuses a field that has an approved rule.
- An approve checks the rule again against the latest profile. So an admin
  cannot approve a rule that the next discovery makes stale again.
- `GET /crm/field-rules` names the columns that each field can fill now. The
  Field map card offers only those columns, and it keeps no copy of the rules.
- The sync keeps the rules that it applied in the cursor row
  `zoho:field_rules`. Before its first provider call, it undoes each rule that
  is not approved now. Then it backfills each new rule.
- A rule enters the applied state in the transaction of its first backfill
  batch, with the mark `backfilling`. The last batch clears the mark. So a
  stop between two batches, then a reject, still undoes the rule.
- `map_record` applies only the rules that the backfill step handled, minus
  the rules that discovery made stale. A rule that an admin approves during
  a run waits for the next run.
- A full read for a rule keeps the mark `rule_reread` in the cursor state of
  the entity while it runs. It stamps nothing and deletes nothing.
- The door `apply_field_rule_from_source` writes only a NULL column of a
  mirrored row, or clears a free column. It refuses to clear a fixed column.
  Each statement names the organization.
- A rule on `probability` gives NULL for a value outside 0 to 100.
- The start over of CRM-X0 and the change of setup of CRM-U5b delete the
  rules. An R8 fence fails when a `crm_` table is in neither `RESET_TABLES`
  nor `RESET_KEEPS`.
- Fences: `tests/unit/test_crm_field_rules_r8.py`,
  `tests/unit/test_crm_field_rules.py`,
  `tests/unit/test_crm_upsert_from_source_fence.py`,
  `tests/unit/test_crm_mirror_readonly.py`,
  `tests/unit/test_crm_reset_r8.py`, `tests/unit/test_crm_u5b_r8.py` and
  `src/app/crm/components/crmQ7a.test.ts`.

#### CRM-Q7b: the proposer (✅ built 2026-10-14)

**When it runs.** Only when an admin presses "Suggest mappings" on the Field
map. Nothing calls the model in the background. One entity is one call. When
proposals already exist for the current profile version, the route returns
them and calls no model.

**What it reads.** The input is metadata only. For one entity it holds:

- the fields that go to `custom`, each with its API name, label and type.
- up to 20 picklist option labels for each field, each cut to 60 characters.
- the legal targets of `FIELD_RULE_TARGETS`, with their types.

It never holds a record value. The prompt builder takes `crm_field_defs` rows
and the target list as its only arguments.

**How it calls the model.**

- It uses `acb_llm.context.acompletion_with_fallback(model="tier-fast",
  feature="crm.field_map", ...)`. The pattern is at
  `routes/email/automation/actions.py:321`.
- `test_internal_ai_is_routed.py` already fences that route.
- Bind the run context (the org and the member) before the call. The H-171
  meter reads both from it.
- Do not use `tier-decide`, because its residency is open (D75).

**What it writes.**

- The answer is a JSON list of `{field_api_name, target_column, confidence,
  reason}`.
- The server drops an item when its field was not in the input, its target is
  not legal, or its types disagree.
- Each item that stays becomes a `proposed` row. The proposer never writes
  `approved`.
- A model error or a bad answer gives a short message, and writes no row.

**Done when.** `tests/unit/test_crm_field_map_ai.py` shows each of these:

1. A test seeds records that hold a canary value. It captures the model call,
   and the canary is not in the input.
2. An illegal target, a type mismatch and an unknown field are dropped.
3. No proposal is ever `approved`.
4. The call goes through `acompletion_with_fallback` with
   `feature="crm.field_map"`, and with the org bound.
5. A second press for the same profile version makes no model call.

**Built as (2026-10-14).**

- The route is `POST /crm/field-rules/suggest {"entity"}` in
  `routes/crm/field_rules.py`. It has the guards of CRM-Q7a: `CRM_MIRROR`,
  `admin:access:manage` and Mirror mode. The body forbids other keys, so a
  body that names an organization gets 422.
- `build_field_map_prompt(fields, targets)` builds the input. Each field
  holds its API name, label, type, option labels and `may_fill`. The targets
  are the open columns that no approved rule fills.
- The model gets only the fields with no decided rule, and only the fields
  that an open column can take. A stale rule counts as decided.
- `_ask_model` binds the admin with `run_context_scope` and
  `bind_run_context(member_verified=True)`. It wraps the leaf call in
  `llm_slot()`, as `actions.py` does. The spec did not name that slot. Outside
  a mailbox job it takes no permit and counts nothing.
- The call has a bound of 25 seconds, because the `/api/crm` proxy cuts a
  request at 30 seconds. A failure or a bad answer gives 502 with the code
  `suggest_failed` or `suggest_bad_answer`, and writes no row.
- The route sends the fields in batches of 40, one call for each, and the
  calls run at the same time. So "one entity is one call" is now one call
  for each batch. The route reads each answer on its own and keeps what it
  can read. `unread` counts the fields of a batch that failed.
- One press for each organization and entity in 60 seconds reaches the
  model. The route sets a tenant Redis key with `NX` and a TTL of 60 seconds
  before the call, through `acb_common.tenant_redis`. A second press gets
  429 "Wait a minute before you ask again." A Redis outage gets 503.
- The insert writes the literal `'proposed'`. Its update replaces only an
  older proposal of the assistant, so a decided rule keeps its row.
- An approve or a reject updates a rule only when its status and target are
  still the ones the route read. Else the admin gets 409 "This proposal
  changed. Reload to see it."
- `mapping.legal_columns` is the one list of the columns that a field may
  fill, and the GET route calls it. The proposer uses `mapping.rule_problem`
  and `mapping.types_agree` for the same rule.
- The Field map card has a "Suggest mappings" button for each entity. It
  shows a spinner while the call runs, and an error under the entity.
- ⚠️ The second-press rule needs an open proposal of the assistant at the
  current profile version. A decided row does not count. An answer that
  keeps no item writes no row, so the next press after the cool-down calls
  the model again.
- Fences: `tests/unit/test_crm_field_map_ai.py` (R8, red first, eleven
  mutations) and `src/app/crm/components/crmQ7b.test.ts` (red first, three
  mutations).

#### CRM-Q10: a reconnect never freezes the mirror

**Gate.** AGENT-SAFE. This is a production hotfix (2026-10-13). It adds no
migration, no route and no flag. `CRM_MIRROR` already gates the sync.

**The id.** The §18.5 P1 row "Layouts and sections" had the id CRM-Q10 until
2026-10-13. It is now CRM-Q14, and this hotfix keeps CRM-Q10.

**The incident (Fracktal, Mirror mode, measured on prod 2026-10-12).**

1. At 15:10 UTC the owner used "Reconnect Zoho (keeps the records)" to grant
   the module scopes of CRM-Q6a. It was the same Zoho account and the same
   connection id.
2. Each consent ran `_DROP_PROFILES_SQL` in `store.save_credential`. So
   `crm_source_profiles` held 0 rows.
3. With no profile, `profiles.budget_for` returns `None`, and the run budget
   falls to the floor `DAILY_CREDIT_BUDGET` (500 credits).
4. The org had spent about 950 credits in 24 hours. So the run budget,
   `max(500 - used_24h, 0)`, was 0.
5. From 15:00 UTC each run stopped at once with the code `budget` and 0
   credits. Discovery restores the profile and the edition budget, but
   discovery needs credits. So the mirror froze until the 24-hour window fell
   below 500 credits.

**The root cause in the code.** A new consent always dropped the profile, also
for the same account. And a run with no profile had no credit for the one step
that makes a profile.

**Scope.**

1. **A consent to the same account keeps the profile.**
   - `store.save_credential` takes `keep_profile`. The default is `False`, and
     it drops the profile as before.
   - The callback (`routes/crm/connection.py`) passes `True` only when
     `_same_account` confirms the account (step 1, 2 or 3 of CRM-X0).
   - The save marks the profile stale: its `fetched_at` moves 7 days back. So
     `_discovery_due` is true at the next run, and discovery reads the new
     scopes.
   - An account that the callback cannot confirm still drops the profile. A
     different account still gets `needs_reset` and saves nothing (CRM-X0).
2. **With the edition unknown, discovery can run.**
   - `engine.DISCOVERY_ALLOWANCE` is 25 credits. The allowance holds when the
     budget is the floor (no profile, or an edition that Zoho did not name),
     the profile is absent or 24 hours old, and the run uses the default
     budget. Then discovery may spend up to 25 credits, also when the default
     budget is spent. A known edition never gets it (review, 2026-10-13).
   - The age rule holds it to once in 24 hours. `_discovery_due` alone does
     not, because pending module fields make discovery due after one hour
     (re-review, 2026-10-13).
   - When less than the allowance is left, discovery reads first, before the
     estimate and the field definitions. It stores the profile. The pipelines
     wait for the normal discovery slot, after the Stage picklist, so a start
     over keeps the picklist order and probabilities (review P1). A run that
     stops before that slot leaves them to the next run, which writes them
     from the stored profile while the org mirrors no Zoho pipeline.
   - When discovery has read the account, the run budget becomes the edition
     budget minus `used_24h`, as before. The credits of this run, discovery
     included, count against it. The module fields and the rest of the run
     obey that budget.
   - A discovery that fails sets the budget back.
   - ⚠️ **Advisory, not fenced: the provider floor.** The check of `ctx.call`
     against `CREDITS_FLOOR` runs only on a count that Zoho reported earlier
     in the same run. The early discovery is the first call of its run, so no
     count exists yet. The 25-credit cap of the allowance bounds it, and the
     floor does not. A fence needs the last reported count kept across runs.
     That is not built.
3. **Sync health names the pause.**
   - `GET /crm/sync/health` returns `credits.resumes_at`. It is the time when
     the credits of the 24-hour window fall below the budget. It is null when
     the window is already below the budget.
   - When the last run stopped with `budget` and `resumes_at` is set, the card
     says "Paused: the daily Zoho API budget is spent. It resumes at HH:MM."
4. **Not changed.** `BUDGET_FRACTION`, `ASSUMED_DAILY_CREDITS` and the runs that
   count toward `used_24h` stay as they are.

**The cost of one discovery (measured).** `ZohoSource.discover` makes 2 + 2 × 4
calls, plus one for each Deals layout. That is 11 credits with one Deals layout
(`test_crm_discovery.py` asserts 11). The allowance of 25 covers 15 Deals
layouts, or 14 retries.

**Done when.**

1. An R8 test reconnects the same account through the real callback. The
   profile row stays, and it is stale. A save with `keep_profile=False` drops
   it. A different account keeps it and gets `needs_reset`.
2. An R8 test starts with no profile and 950 credits spent in 24 hours. An
   incremental run and a reconcile run each discover, store the profile, use
   the edition budget, and end `ok`.
3. That test fails without the fix: the run stops with `budget` and 0 credits.
4. A hermetic test shows that a reported credit count under `CREDITS_FLOOR`
   still stops discovery before its call. This guards the order in
   `ctx.call` only. Production does not reach that state (see the advisory
   note above).
5. An R8 test shows `credits.resumes_at` for a spent window, and null for a
   window under the budget.
6. A vitest shows the pause sentence with its time.
7. Review, 2026-10-13. An R8 test does a start over, spends the window, then
   imports. The picklist order and probabilities hold. A second test shows
   that a run that stopped early leaves the pipelines to the next run.
8. Review, 2026-10-13. An R8 test shows that an unknown edition gets the
   allowance once in 24 hours. Another shows that a known edition with a
   spent window gets none, and stops on `budget`.

**Fences.** `tests/unit/test_crm_q10_reconnect_r8.py` (R8, `_DB_GATE`),
`tests/unit/test_crm_reset_r8.py`, `tests/unit/test_crm_discovery.py`,
`tests/unit/test_crm_sync_health_r8.py` and
`src/app/crm/components/crmQ9.test.ts`.

**Verification.**

```bash
uv run pytest tests/unit/test_crm_q10_reconnect_r8.py tests/unit/test_crm_reset_r8.py \
  tests/unit/test_crm_discovery.py tests/unit/test_crm_sync_health_r8.py -q
cd workbench/control_plane && npx vitest run src/app/crm/components/crmQ9.test.ts
```

**Built as (2026-10-13).** ✅ Built. No migration and no flag.

- `store.save_credential(keep_profile=...)`. `_STALE_PROFILES_SQL` moves each
  `fetched_at` of the connection 7 days back. The callback passes
  `keep_profile=verdict is True`.
- `engine.DISCOVERY_ALLOWANCE = 25`. `_discovery_allowance_due` reads the
  four conditions, and the profile age is one of them. `_execute` runs `_discover` first when they hold, with
  `ctx.pipelines_deferred` set. `_discover` reads at most once in a run, and
  it sets the edition budget before the module fields.
  `_mirror_deferred_pipelines` writes the pipelines at the normal slot.
- `runs.resumes_at` reads the window with one window function, on the filter
  of `credits_used_24h`. `GET /crm/sync/health` returns it as
  `credits.resumes_at`, and `statusLines` in `lib/syncHealth.ts` writes the
  pause sentence.
- `test_crm_reset_r8.py` now expects the first same-account consent to keep the
  profile.

### 18.8 CRM-Q16: hold a module, and sync one module on its own (2026-10-15)

**Why.** On 2026-10-15 the first import of DEWiN Solutions read 805 contacts
and 3,848 of 18,674 notes in five minutes. In the same window the gateway pool
ran dry. A member's sign-in failed twice, and the email reads hit the statement
timeout.

The owner paused the org and asked for two things. An admin must be able to
sync one module at a time. The product must suggest that when one module
holds a lot of data.

**Owner decisions (2026-10-15, in chat).**

| Question | Answer |
|---|---|
| What does the first import do with a large module? | It holds the module and suggests a sync of it on its own. The rest syncs |
| When is a module large? | Above 5,000 records in the provider count (`LARGE_MODULE_RECORDS`) |

**The keys.** A hold names a count key of `crm_sync_runs.counts`:
`organizations`, `contacts`, `leads`, `deals`, `activities` (notes, calls and
meetings), `tasks`, or `module:<ApiName>`. The card already lists these keys.

**The store.** Migration 269 adds `crm_settings.sync_holds`, a JSONB map from
a key to `{"held": bool, "by": "auto" | "admin", "count": int | null, "at": iso}`.
An empty map holds nothing. An entry with `held: false` records that an admin
turned the module on, so the next import does not hold it again.
`gateway/crm_sync/holds.py` is the one reader and the one writer.

**The engine.**
1. A held key is not read. Its changed pass, its deleted pass and its generic
   module step return at once. The run counts `held: 1` under the key.
2. A held core entity does not keep the plan at `import`. `plan()` skips it,
   as it skips an optional entity. So the deleted lists of the other entities
   still run.
3. **Auto-hold.** An `import` run reads the counts with `_estimate` before the
   first record read. Then it holds each key whose count is above
   `LARGE_MODULE_RECORDS`, with `by: "auto"`. That applies only when the key has no entry yet and
   its first import is not done. A generic module does the same after
   `_module_estimate`.
4. **One module on its own.** `POST /crm/sync/zoho` takes an optional body
   `{"only": "<key>"}`. The run then reads only that key, also when it is held.
   It does not read the other keys, and it counts nothing under them. A held
   key stays held. The admin clicks again until the module is in, or turns it on.
5. A hold deletes nothing. The rows that a held module mirrored stay.

**The routes.**
- `PUT /crm/sync/modules/{key}` with `{"sync": bool}`. It needs
  `admin:access:manage` and `CRM_MIRROR`. It writes `held: !sync, by: "admin"`.
  An unknown key answers 422. The key is checked against the fixed list, or
  against the modules of the source profile for `module:<ApiName>`.
- `GET /crm/sync/health` adds `holds`, the map of the store.

**The card.** Each entity row of the Sync health card shows a "Sync" switch.
A held row shows a "Held" badge and the sentence: "<Label> has <n> records in
Zoho. Sync it on its own when Metorite is quiet, so the rest stays fast". It
also shows a "Sync it on its own" button, which posts `only`.

**Fences.** `tests/unit/test_crm_sync_holds_r8.py` (R8) and `syncHealth` tests
in `crmQ9.test.ts`.

**Not in this slice.** Pacing inside one module, and a cheaper write of an
activity whose parent cannot exist. The owner moved the activities of DEWiN
to "later".

**Review round (2026-10-15).** The adversarial review found two P1 and four
P2 defects. The build fixed each one:

- A held parent (`organizations`, `contacts`, `leads`, `deals`) makes its
  children land with no link. The engine marks the parent `held_skipped` in
  its cursor. Its next read, released or on its own, re-reads the entities in
  `DEPENDENTS` once, through the CRM-Q15 `recovering` path.
- The estimate sums tasks into `activities`. The hold decision counts by
  COUNT KEY (`ctx.key_counts`), so `tasks` is held on its own. A resumed
  import holds nothing again: its first try did.
- An import run reads the deleted list of each entity whose first import was
  done when the run began. A released hold no longer stops every delete.
- `plan()` asks a full compare of an entity when its deleted cursor and its
  last compare are both older than `GAP_RECONCILE` (50 days). A held key and
  a hidden module are never due. One completed compare then answers for 50
  days. So a deleted list that never moves cannot ask on every run. It is one
  strike, as the org-level gap is today.
- A start over clears `sync_holds` (`holds.clear`), in both reset paths.
- `PUT /crm/sync/modules/{key}` accepts `module:<ApiName>` only for a generic
  module of the profile. The auto-hold writes only a key with no entry, so an
  admin's choice made while the run planned stays.
- The card suggests a hold only for a key with no entry that still has
  records to sync. A held row shows a neutral badge and no difference badge.

**Round two (2026-10-15).** Three rules came from the second review. A resumed
import derives its hold counts from the saved estimate, which now carries
`tasks` on its own key. An estimate from before this slice counts once more.
An "on its own" run also reads each unheld parent of its keys, incrementally.
So a child of a new parent keeps its link.

**Round three (2026-10-15).** A re-read of the children bounded to the hold
lost records in two cases. One is a child whose import never ran. The other
is a child made between the parent's last read and the hold. So the re-read
of a held parent's children is a FULL read, on purpose.

An "on its own" run reads an unheld parent for its changes only. It does no
walk, no first import, no re-read, no deleted list and no deal roles for that
parent. A parent that is not in yet, is mid-walk, or still carries a hold or
refusal mark is left to the next normal run. So no relink is lost.

Two items stay open in `HANDOFF.md`. H-320 is the edge of the shared
checkbox. H-321 is a generic module held past the 60 days of the deleted list.

### 18.9 A custom CRM that reads well, and a mapping that the admin only approves (CRM-Q17 to CRM-Q22, 2026-10-16)

**Status (2026-10-16).** CRM-Q17a-1 (#1093, migration 274) and CRM-Q18-1
(#1094, migration 277) are merged, and both are dark. CRM-Q17a-1b,
CRM-Q17a-2, CRM-Q18-1b and CRM-Q18-2 are built in the batch branch
`crm-batch-m`, with no migration, and they are not merged. CRM-Q17a-2 and
CRM-Q18-2 are dark behind the same flags as their backends. CRM-Q18-3,
CRM-Q19, CRM-Q20-1 and CRM-Q20-2 have their own status lines below, and
none of them is merged. CRM-Q17b, CRM-Q20-3, CRM-Q21 and CRM-Q22 are
specified, not built. The batch branch `crm-batch-m` holds `origin/main`
with Batch I (#1111) under it.

**Status (2026-10-16, CRM-Q18-3).** The branch `crm-q18-3-fill` builds
CRM-Q18-3, with migration 280. A fixed column opens only for an org on
`CRM_FILL_RANK_ORGS`, so it is dark until that flip.

**Status (2026-10-16, CRM-Q19).** The branch `crm-q19-executor` builds
CRM-Q19 on `crm-batch-m`, with no migration and no flag. It is not merged.
`CRM_MIRROR` keeps the route of the preview dark, as it keeps the plan
routes dark.

**Status (2026-10-16, CRM-Q20-1).** The branch `crm-q20-1-ai-mapping` builds
CRM-Q20-1 on the Batch M branch, with no migration. It is not merged. It is
dark: no org is in `CRM_DECIDE_ORGS`, and each `crm.map_*` mode is `off`.
Both are owner flips. CRM-Q20-3 is not built.

**Status (2026-10-17, CRM-Q20-2).** The branch `crm-q20-2-suggestions`
builds CRM-Q20-2 on the Batch M branch, with no migration and no flag of its
own. It is not merged. A suggestion shows only after the pipeline of
CRM-Q20-1 writes one, so the owner flips of CRM-Q20-1 keep it dark.

**Status (2026-10-17, CRM-Q17b).** Built 2026-10-17 on `crm-batch-m2`, not
merged. No migration. Items 2 and 3 read `entities` of `GET /crm/mode`, which
the gateway sends only for an org on `CRM_FILL_RANK_ORGS`, so they are dark
until that flip. The "Built as" list under the ticket holds the detail.

**Design record.** The owner's design page is "Source Mapping Studio" v4.
Its link is https://claude.ai/artifact/QcBY3s2ATxo3Kb9QCpR3Zr. This section
is the build contract, and it wins where the two differ.

v4 replaces v3 of the same page. Three reviews made v4, at the owner's request. They checked
the token cost of the engine and the admin's path. They also rendered the
CRM app with DEWiN's data shape.
They used the repo skills `impeccable`, `apple-design` and `visual-review`.

#### 18.9.1 Owner decisions (2026-10-15 and 2026-10-16, in chat)

| Question | Answer |
|---|---|
| Who maps a source into Metorite? | AI does all the mapping work. The admin gives only the final approval |
| Which AI? | The decide tier, as far as possible (`tier-decide`, `acb_llm.decide()`) |
| May CRM data go to the decide tier? | Yes. D100 (2026-10-13) covers every app. The owner confirmed it for the CRM on 2026-10-16 |
| Who pays? | The customer, in AI credits (D100 item 3) |
| What arrives before a mapping exists? | Everything. Each module and each custom field lands from the first sync |
| Labels in Mirror mode? | The org's own source labels. This amends D95.2 for Mirror mode only. A Native CRM keeps "Companies" |
| How far does a custom module stand in for a core one? | Overlay first (CRM-Q20), promote later (CRM-Q21) |

**Open, with a recommendation (design page, "Your calls").**

1. May a choice that changes only the view apply with no approval? It moves
   no record, and it has Undo. Recommended: yes. Until the owner answers,
   CRM-Q17 applies view choices as display defaults, as today. CRM-Q20 asks
   for every other choice.
2. May Metorite read Zoho's own list views? It needs the scope
   `ZohoCRM.settings.custom_views.READ`, so each connected org must
   reconnect once. Recommended: ask for it on new connections only.
3. May one org's approved choices help another org? Recommended: no.

**Superseded.** CRM-Q7b keeps `tier-fast` because "residency is open (D75)".
D100 closed that question. CRM-Q20 replaces the CRM-Q7b proposer.

#### 18.9.2 What the reviews found

**The app (visual-review, DEWiN's shape, invented values).** The CRM renders
a custom Zoho with no error. But each screen is laid out for a standard Zoho
org. Title, Email and Phone are empty on all 805 contacts, and they are the
default columns. 43 of 81 contact fields are under 20% filled.

A record page shows 76 rows (an Invoice shows 236), mostly empty. Leads draws
22 filter controls. The CRM opens on the Deals board, which DEWiN turned off
in Zoho. A keyboard cannot open a record from any list (P0, all orgs). PR
#1066 fixes that P0, outside this section.

**The engine (token review).** v3 asked about each field of each module.
For DEWiN, that is about 1,650 decide questions and 560k input tokens. v3
also used a larger model for new options. The admin then approved about 1,847 decisions as one
plan. Most of those questions decide nothing:

- A module that stays its own module needs no mapping. The generic store
  (CRM-Q6a) already shows each of its fields. For DEWiN that is 18 of 22
  modules and about 1,300 fields.
- Only an empty core slot needs a role. DEWiN has two: Companies and Deals.
- A target needs one question ("which field fills Email?"), not one question
  for each field. The store already allows one approved rule for each
  target column (`routes/crm/field_rules.py`).
- Code answers most targets: fill rate, value patterns, a unique type, the
  Zoho display field, and the lookup target.
- No choice needs a larger text model. A parameter, such as the first month
  of a fiscal year, is a choice question.

**Real data, after DEWiN's import (2026-10-15, counts only).** The first
run after CRM-Q16 took 7 minutes and 155 credits, and the pool stayed
healthy. CRM-Q16 held Invoices (31,924 records) and Payment Received (8,681)
by itself. Commercials, Quotes and Sales Orders hold 0 records in Zoho.

So the design page's example, "Commercials as Deals", does not fit DEWiN. No
module is a sure candidate for Deals, so the pipeline makes no suggestion,
and CRM-Q17b hides the empty Deals row. The custom modules fill better than
Contacts. Operator Associates has 71 of 127 fields over 80% filled, and 35
under 20%.

The run also found two gaps, H-326 and H-327. Payment Made holds 3,003 of
Zoho's 4,947 records. 1,145 Zoho tasks were skipped, because their parent is
a custom-module record.

**The admin's path (impeccable, apple-design).** The admin must see useful
records at once, and approve a result, not a table of rules. A suggestion
shows where the gap is. No confidence number and no engine word reaches the
screen ("value_map", "plan v1", "0.68").

#### 18.9.3 The fill rank

The fill rank is the one input of CRM-Q17. It needs no AI.

1. After a run changes an entity or a module, the sync computes `filled`,
   `total` and `distinct_count` for each key. One SQL
   statement per entity does it. A key of an entity that did not change keeps
   its last numbers.
2. The keys are the real columns behind the list columns. They also include
   each standard field of the four core entities, each `custom` key, and each
   key of a module's `fields`.
3. Only the sync writes them, in its own tenant session after the module step
   (R5). They live in one new tenant table with FORCE RLS. Not on
   `crm_field_defs`, because a standard column has no row there. Not on the
   source profile, because the profile is versioned and hashed.
4. **Cost bound.** The sync computes an entity again at most once in 24
   hours. An entity whose first import finished in the same run is the
   exception. An R8 test measures the
   statement on 30,000 module rows.
5. `GET /crm/fields/{entity}` and the module list and record routes serve
   them, on each field definition. No request computes them.
6. **Ship dark.** The list `CRM_FILL_RANK_ORGS` names the orgs that get the
   fill rank and the source labels. It ships empty, and `*` means every org.
   An org outside the list gets no fill work and sees the CRM as before. A
   flip is gate `enforcement-flip`.
7. A Native CRM is not in this slice. It never runs a sync, so it needs its
   own writer. A later ticket adds one.

#### 18.9.4 The engine of the mapping: a fixed pipeline

The mapping is one pass with no loop and no planning. It is a pipeline that
calls the decide tier, not an agent. A scripted fake of `decide` tests each
branch.

| Step | What | Tokens |
|---|---|---|
| 1. Shape | The fill rank, plus a pattern class for each field (for example "94% look like an email") | 0 |
| 2. Slots | Find each empty core slot. A slot is empty when Zoho turned the module off, or it holds no records | 0 |
| 3. Code | Answer what code can. A module named like the slot fills it. One field over 90% email-shaped fills `email`. One currency field fills `amount`. The Zoho display field is the name. A lookup names its parent. "Won" and "Lost" are known stage names. A field with 0% fill is never offered | 0 |
| 4. Decide | One request for each entity with an open target. The state holds the candidate fields as named objects. Each question asks which field fills one target, or `none` | about 5 requests |
| 5. Re-ask | A question under 0.75, or with its top two within 0.15, goes again with 5 sample values | about 2 requests |
| 6. Draft | The draft runs on 200 sampled records in memory, for the preview. Nothing changes until the admin approves | 0 |

**Rules for token use.**

1. At most 16 questions share one `state`. One entity fits in one request.
2. The state names each field by path (`` `fields.f7` ``). A question never
   copies a value.
3. A value that looks like a person's email, phone or name sends its pattern
   class only, also in step 5 (amended by D247, see `work_plan.md` §3).
4. Confidence comes from the answer's `probabilities` (`acb_llm/decide.py`).
   No question asks for certainty.
5. Each module keeps a hash of its schema. An unchanged schema makes no
   decide call.
6. A run has a token cap. Past it, the run stops, keeps a draft, and the sync
   keeps the last approved plan.
7. A result that stays unsure makes no suggestion. The admin can still pick a
   module by hand.

**The estimate for DEWiN.** About 35 to 45 questions in 5 to 7 requests,
about 25k input tokens, about USD 0.001. The decide client does not return
`usage` today, so the run logs its request ids, and a join to `usage_event`
gives the measured count. One probe sends the same state with 1 question and
with 16 questions, to learn whether the vendor bills the state once.

**What applies with no approval, and what waits.**

| Kind of choice | Example | Rule |
|---|---|---|
| Changes only the view | Columns, hidden empty fields, folded modules, labels | Applies, with Undo (owner call 1) |
| Changes nothing | A new field on a module that stays its own module | Applies. It shows with its module |
| Changes what records mean | Commercials plays Deals. A new picklist value is a Lost stage | Waits for the admin, always |
| Moves records | Promote Commercials into the core tables | Waits for the admin, after a download |

#### 18.9.5 Seams

- **The decide call** goes through `gateway/decide_features.py` (`ask`), and
  never calls `acb_llm.decide` directly. The mapping adds three features:
  `crm.map_role`, `crm.map_target` and `crm.map_stage`. Each starts `off`.
  Each must join `FEATURES`, `REGISTERED` and `ON_FEATURES`, or `on` reads
  as `off`.
- **One `ask()` for each entity**, not one for the run. One failed request
  voids each request of the same call. A 402 starts the cool-down of the
  whole org, so the pipeline checks `cooling()` first and resumes later.
- **Rollout** is `off`, then `shadow`, then `on`, for each feature (D100
  item 2). In `shadow` the pipeline asks "which field fills Email?" on orgs
  where the standard Email is filled. That field is the answer key, and the
  log line holds the agreement count only, never a field name.
- **No text model.** CRM-Q20 has no L3 rung.
- **The source seam** stays `crm_sources/registry.py` (D95.4).
- **Tenancy (R5).** A new table carries `organization_id` with FORCE RLS. The
  organization comes from the server, never from a request.
- **The screens** use the shared parts only. The design page names the part
  of each screen.

#### 18.9.6 Tickets

| Ticket | Slice | Gate | Size | Waits for |
|---|---|---|---|---|
| CRM-Q17a (Q17a-1 merged, #1093. Q17a-2 🔨 built 2026-10-16, not merged) | Lists and records by fill rank, in two slices (Q17a-1, Q17a-2). No AI | AGENT-SAFE | M | — |
| CRM-Q17a-1b 🔨 built 2026-10-16, not merged | A "still empty" check of a stale entity, in each run. No AI | AGENT-SAFE | S | CRM-Q17a-1 |
| CRM-Q17b 🔨 built 2026-10-17, not merged | Getting around: rail, first screen, filters, Columns, phone, Sync health. No AI | AGENT-SAFE | M | CRM-Q17a |
| CRM-Q18 (Q18-1 merged, #1094. Q18-2 and Q18-3 🔨 built 2026-10-16, not merged) | One plan: a table of versions, and the live rule set | AGENT-SAFE | M | — |
| CRM-Q18-1b 🔨 built 2026-10-16, not merged | Two deadlocks of the plan lock, found on a real database | AGENT-SAFE | S | CRM-Q18-1 |
| CRM-Q19 🔨 built 2026-10-16, not merged | The executor and the 200-record preview | AGENT-SAFE | M | CRM-Q18 |
| CRM-Q20 (CRM-Q20-1 🔨 built 2026-10-16, CRM-Q20-2 🔨 built 2026-10-17, neither merged) | The pipeline, the suggestion, the panel, Undo, and Settings → Suggestions | AGENT-SAFE | M + M | CRM-Q19 |
| CRM-Q21 | Promote a module into a core entity | AGENT-SAFE | L | CRM-Q20 |
| CRM-Q22 | Zoho changes as suggestions, then a CSV source, then HubSpot | AGENT-SAFE. The HubSpot app is OWNER-GATE | M + M | CRM-Q20 |

A flag flip to `shadow` or `on` for an org is gate `enforcement-flip`.

**CRM-Q17a · Lists and records by fill rank.** It ships in two slices. The
spec audit of 2026-10-16 narrowed it.

**CRM-Q17a-1 · The backend.** Done when:

1. A migration (next free number at build time) adds the tenant table of the
   fill numbers, with FORCE RLS. It is expand-only and passes
   `test_tenant_coverage.py`.
2. The sync writes the numbers of §18.9.3 for each org in
   `CRM_FILL_RANK_ORGS`, under its cost bound. An R8 test proves each case.
3. `GET /crm/fields/{entity}` (also with `?layout=1`) and the module list and
   record routes serve `fill` and `distinct` on each definition.
4. `GET /crm/fields/{entity}` serves `empty_columns`: the standard keys of
   the entity with `total > 0` and `filled = 0`. The name column and
   `last_activity_at` never show in it. One gateway function gives the set.
5. The CSV export leaves out each key of `empty_columns`, through the same
   function. `test_crm_export.py` stays green, and its static parity test
   does not change.
6. In Mirror mode, one route serves the source's plural and singular labels
   of the four core entities. In Native mode it serves none.
7. An org outside `CRM_FILL_RANK_ORGS` gets none of items 2 to 6.

**Built as** (2026-10-16, migration 274):

- `crm_field_fill` holds one row for each `(organization_id, entity, key)`.
  A custom field of a core entity has the key `custom.<key>`.
- `crm_sync/fill.py` writes the numbers after the module step. The cursor
  row `zoho:fill_rank` keeps the time of each entity, and the changes that
  wait for the 24-hour bound. A field rule that a run applies or undoes also
  changes its entity.
- A value counts as filled unless it is NULL, empty, blank, `[]`, `{}` or
  `false`. A Zoho checkbox sends `false` when nobody ticks it. The number 0
  counts as filled.
- `fill` is the share `filled / total`, from 0 to 1. Both numbers are `null`
  outside the list.
- `distinct` counts the different filled values in a sample of 2,000
  records, the ones with the lowest ids. It is exact up to 2,000 records.
  Above that it is a lower bound, and it never passes 2,000.
- The layout carries `empty_columns`. The plain read is a bare list, so it
  carries `fill` and `distinct` on each row, and no `empty_columns`. A joined
  list column shows in both words, for example `company_id` and
  `organization_name`.
- Stale numbers give `empty_columns: []`. The numbers of an entity are stale
  in four cases. It has no stamp. It is pending. One of its field rules
  changed. A run that started after its stamp changed or re-linked one of
  its rows. The run counts show that last case. They also show a run that
  failed, and a run while the flag was off.
- A run that finds no change moves the `checked` mark of the entity to its
  own start, and the next scan starts there. So an entity that changes in
  most runs often serves `[]`.
- The CSV export drops a key of `empty_columns` only when each row of the
  file has an empty cell for it.
- `GET /crm/mode` carries `labels`, by API slug, in Mirror mode for a listed
  org. In every other case the body has no `labels` key. The route reads only
  `profile -> 'modules'`.
- Cost: `filled` groups by key only. On 30,000 module rows with 236 fields of
  unique values, the statement took 5.4 s in the R8 suite (35.5 s in the
  first build). Each statement runs under a 30 s `statement_timeout`.
- A run computes at most one entity above 5,000 records, and the others wait.
  It commits the stamp first, then reads with no lock on `crm_settings`,
  then writes the numbers in a short page. An entity that fails waits 24
  hours, and the run goes on.

**CRM-Q17a-1b · A "still empty" check of a stale entity (2026-10-16).** The
diff review of CRM-Q17a-1 found the gap.

**The gap.** `fill_rank.empty_columns` serves `[]` while the numbers of an
entity are stale. An entity that changes in most runs waits in `pending` for
the 24-hour bound, and `pending` is stale. So such an entity serves `[]` for
most of the day, and CRM-Q17a-2 item 1 hides almost nothing.

**The choice: in each run, not at read time.** §18.9.3 item 5 says that no
request computes the numbers. A check at read time breaks that rule, and it
scans a core table on each open of a list. So the sync makes the check, as
the last part of `fill.refresh`.

Done when:

1. At the end of `fill.refresh`, the sync checks each core entity that is
   still stale. It checks an entity only when its stored numbers give at
   least one key of `fill_rank.empty_set`, and its first import is done.
2. One statement for each such entity reads only those keys, in one scan of
   the core table. It takes `(key, value)` pairs from
   `jsonb_each(to_jsonb(t))` with a filter on the keys, as `fill._core_pairs`
   does. So a NULL column gives the JSON `null`, which `fill.FILLED_SQL`
   counts as empty. It then computes `bool_or` of `FILLED_SQL` by key. The
   keys come from `fill_rank.standard_keys`, never from a request.
   ⚠️ Do not use `to_jsonb(column)` alone. For a NULL it gives SQL NULL,
   `FILLED_SQL` then falls to `ELSE true`, and no column is ever empty.
3. The fill row (`zoho:fill_rank`) keeps the result under a new key
   `still_empty`. For each entity, it holds the keys that stayed empty and
   the database time of the statement. No migration: the cursor state is
   `jsonb`.
4. `fill_rank.empty_columns` serves the `still_empty` keys of a stale entity
   when four conditions are true. Else it serves `[]`, as today.
   - The entity has a stamp, and none of its field rules changed. That is
     the rule test of `stale_entities`.
   - The check has a time.
   - No sync run that started after that time counted an `upserted`, a
     `deleted` or a `relinked` row of the entity (`_CHANGED_SQL`).
   - No rule of the entity has `backfilling` true in the cursor row
     `zoho:field_rules` (`crm_sync/field_rules.applied_of`). A backfill can
     take more than one run, and no run count records the rows it writes.
5. The check never hides a filled column. A key that the stored numbers show
   as filled is never checked, and never served as empty. A key that the
   check finds filled leaves `still_empty`. A failed statement writes no
   entry for its entity, so that entity serves `[]`.
6. **Cost bound.** At most one statement for each core entity in a run, so 4
   at most. The sync skips the statement when no run changed the entity
   since its last check. The statement runs under a LOCAL
   `statement_timeout` of 5 s.
7. An R8 test measures the statement on 30,000 rows of `crm_contacts` with 10
   empty keys. It asserts a bound that the build measures. If the time is
   above 1 s, the builder limits the check to an entity of at most
   `fill.LARGE_ROWS` records, and records the time here.
8. A generic module gets no check. `empty_columns` serves the standard keys
   of a core entity only.
9. R8 tests in `test_crm_fill_rank_r8.py` prove six cases.
   - A stale entity whose empty key stays empty serves that key.
   - A key that a run filled before the check is not served.
   - A rule with `backfilling` true makes the entity serve `[]`.
   - A run that starts after the check and changes a row gives `[]` again.
   - A failed statement gives `[]`.
   - An org outside `CRM_FILL_RANK_ORGS` gets no check.

Files: `crm_sync/fill.py`, `routes/crm/fill_rank.py`,
`tests/unit/test_crm_fill_rank.py` and `tests/unit/test_crm_fill_rank_r8.py`.
Gate: AGENT-SAFE. Size: S. Waits for: CRM-Q17a-1 (merged, #1093). Build it
before CRM-Q17a-2, or with it. Verify with the backend command of §18.9.7.

**Built as (2026-10-16).** No migration and no flag of its own.

- `fill.check_statement` holds the one statement, and `fill.check` runs it.
  A key stays empty only when the statement gives it `filled` false. A key
  with no row is not served, because the entity then holds no record.
- The fill row holds `still_empty`, as `{entity: {"keys": [...], "at":
  ...}}`. The time `at` is `now()` of the transaction of the check.
- `fill_rank.empty_columns` reads the two cursor rows once. For a stale
  entity it asks `checked_keys`, which holds the stamp, the rule test and
  the backfill test. Then it asks `changed_since`, which runs `_CHANGED_SQL`
  from the time of the check.
- `still_empty_set` serves a key only when `empty_set` also gives it from
  the stored numbers. So the check can take a key away, and it can never
  add one.
- The sync keeps an entry only for a stale core entity whose first import
  is done and whose stored numbers give an empty key. It also drops the
  entry after a failed read or statement, a changed field rule, or new
  numbers. `_due` drops the entry of a changed rule before the new rule
  marks reach any write.
- The sync skips the statement when the entity has an entry and no run
  changed the entity after its time.
- Cost. On 30,000 contacts with 236 custom fields of unique values and 10
  empty keys, the statement took 0.53 s to 0.91 s in five runs on a
  developer machine. That is below 1 s, so the check has no limit on the
  size of the entity. The R8 test asserts 4 s, below the 5 s timeout.
- A contact has 9 standard keys that can be empty. The cost test also reads
  `last_activity_at`, so it reads 10 keys.
- The check cannot see a write that no run count records, for example a
  direct SQL update. CRM-Q17a-1 has the same limit, and the CSV export
  still keeps a column that a row fills.
- Fences: 6 unit tests in `test_crm_fill_rank.py` and 11 R8 tests in
  `test_crm_fill_rank_r8.py`. Eleven mutations, one for each key rule, each
  made a fence fail.

**CRM-Q17a-2 · The screens.** It waits for CRM-Q17a-1. Done when:

1. The list hides each key of `empty_columns`.
2. With no saved choice, the list shows the custom fields with the highest
   fill, up to the column limit. A saved view or a member's choice wins. The
   code tells "nothing saved" from "saved empty".
3. A list cell does not wrap. Long text ends in an ellipsis, and the full
   text is in its title.
4. A record whose owner is not a member shows `custom._owner_name`, with
   "Zoho only". The key `_owner_name` leaves the Fields tab.
5. Overview shows the filled fields first, by fill rank. The Fields tab keeps
   the sections it draws today and has a filter box. It folds the empty
   fields behind "Show n empty fields".
6. The record page leaves out the Zoho system keys `Layout`, `Record_Image`
   and `Tag`. One named constant holds the list.
7. In Mirror mode a core entity shows the source's plural label. For
   example, Contacts shows as "Existing Sites". The rail, the list heading
   and the record show it. A Native CRM shows "Companies" as before.

Backend files: `crm_sync/engine.py` (or a module beside it),
`routes/crm/fields.py`, `routes/crm/modules.py`, `routes/crm/export.py`,
`routes/crm/core.py` and `tests/unit/test_crm_export.py`.

Frontend files, under `src/app/crm/`: `lib/columns.ts`, `lib/fields.ts`,
`lib/views.ts`, `RecordList.tsx`, `FieldsPanel.tsx`, `RecordSheet.tsx`,
`ModuleRecordSheet.tsx` and `CrmRail.tsx`.

**Built as** (2026-10-16, branch `crm-q17a-2-fill-ui`, no migration):

- No gateway file changed. CRM-Q17a-1 already serves each number and label
  that the screens read, so the backend files above needed no edit.
- **The one switch.** Each surface that reads the fill rank draws as before
  when no field definition carries a `fill` number (`fillRankOn`). The
  gateway sends the numbers only for an org on `CRM_FILL_RANK_ORGS`, so the
  flag stays the one switch. A Native CRM gets no numbers.
- Item 1: `shownColumns` in `lib/columns.ts` leaves out each key of the
  layout's `empty_columns`. The first column always shows.
- Item 2: `defaultColumns` takes the pickable fields with the highest fill,
  up to `MAX_COLUMNS` (5). A tie goes to more different values, then to the
  position. A fill of 0, a hidden field and a key of `ZOHO_SYSTEM_KEYS` are
  never a default. `readColumns` gives `null` for nothing saved and `[]` for
  saved empty. A saved view keeps `null` and `[]` apart too. A view saved
  with nothing chosen goes on following the fill rank.
- Item 2 changes the meaning of an old view whose `columns` is `null`. It
  showed no custom column, and now it shows the defaults, while the fill rank
  is on.
- Item 3: a list cell does not wrap. It ends in an ellipsis at `max-w-xs`,
  and its title holds the full text. Chips in a cell stay on one line. This
  item has no switch.
- Item 4: `zohoOwnerName` reads `custom._owner_name` only when the record has
  no `owner_email`. The list, the summary header, Overview and the layout's
  Fields tab show "Name (Zoho only)". This item has no switch.
- Item 5: Overview ranks the filled fixed fields with the custom fields that
  the record fills, at most `OVERVIEW_FIELDS` (8) of them, by fill. The empty
  fixed fields follow. The visual review found a Mirror contact whose
  Overview showed one name and six dashes, so the filled custom fields joined
  the rank. The Fields tab, the layout's Fields tab and the module record
  page share `FoldedFields`. That part holds the filter box and "Show n empty
  fields".
- Item 6: `ZOHO_SYSTEM_KEYS` in `lib/fields.ts` is the one list, and
  `hiddenOnRecordPage` reads it. The rows of each record page leave the keys
  out. This item has no switch.
- Item 7: `useSourceLabels` reads `GET /crm/mode` in Mirror mode only. The
  rail, the list heading, the phone title and the record noun read it.
- Fence: `src/app/crm/components/crmQ17a2.test.ts`, with 15 mutations, each
  red. The golden file `c4b-flag-off/list.html` changed for item 3 only.

**CRM-Q17b · Getting around.** Done when:

1. The custom modules fold into one rail group, with the modules that hold
   records first. Reports and CRM settings stay in view at 1440 × 900.
2. A core row that Zoho turned off and that holds no records leaves the rail.
3. `/crm` opens on the first row that holds records.
4. An entity with no records says why: "Deals is turned off in your Zoho", or
   "No records yet". "Nothing matches this view" shows only with a filter.
5. The filter bar shows Owner and the 3 fullest picklist filters. The rest
   sit behind "Filters (n)".
6. The Columns picker has a search box, shows the chosen fields first, and
   shows "% filled" beside each field. A disabled box looks disabled.
7. At phone width, each list row is a two-line card.
8. Sync health opens with a "Needs you" block: held, large and turned-off
   modules, each with one action. The Sync switch of a turned-off module is
   disabled. The detail table folds.

Each item is checked with the `visual-review` skill in light mode, compact
density, a changed accent and 375 px.

**Built as** (2026-10-17, branch `crm-batch-m2`, no migration):

- **The data.** `GET /crm/mode` gains `entities`: for each core slug,
  `records` and `turned_off`. `fill_rank.entity_states` reads four `EXISTS`
  and the four core cursor rows. `turned_off` is the cursor mark
  `unavailable` with the reason `hidden`. A missing scope is not "off".
  The gateway sends the block only in Mirror mode, for an org on
  `CRM_FILL_RANK_ORGS`. Each other org reads the body of before. Fence:
  `test_crm_fill_rank_r8.py`.
- Item 1: `railSections` in `lib/views.ts` splits the rail. The group is
  "More modules". It opens while one of its modules is on screen, and its
  rows scroll in a `max-h-64` box.
- Item 2: `hiddenCoreRow`. A row that a module plays stays.
- Item 3: `landing`. A bare `/crm` waits for the reads, then replaces the
  address. With no `entities`, a module that plays Deals opens in place of
  the empty Deals board (Batch M review).
- Item 4: `emptyListLine` is the one rule of a list and a board. In Mirror
  mode with no filter, it keeps the CRM-Q20-2 line "Your Zoho sent no …".
  A Native list says "No records yet."
- Item 5: `splitFilters`. "Filters (n)" counts the filters in force
  behind the button, and it opens when one is in force.
- Item 6: `ColumnChoices` has "Find a field", the heading "Shown in the
  list" and `fillLabel`. A disabled box has a muted label and a tip.
- Item 7: `RecordCards` in `RecordList.tsx`, at `isMobile`.
- Item 8: `needsYou` in `lib/syncHealth.ts`. The actions are "Check again"
  for a module that Zoho refuses, "Sync it on its own" for a held module
  and "Hold it" for a large module. "Check again" is a run of one key, and
  `engine._unavailable_now` now lets that run ask at once (fence:
  `test_crm_hidden_module_r8.py`). The table and the list of Zoho modules
  fold under "Show the details".
- Batch M review: the search box names the list with the source label, and
  the preview panel stacks its records below `sm`.
- Fence: `components/crmQ17b.test.ts`. The golden files `list.html` and
  `filters.html` of `c4b-flag-off` come from this tree.

Fix round 1 (review of 2026-10-17):

- P1. The landing happens once for each mount of the page (`landingPlan`).
  A bare `/crm` is also the address of the Deals board. So before the fix, a
  click on Deals sent the member back to the landing row, and a new read of
  the mode could do the same. Fences: the `landingPlan` cases in
  `crmQ17b.test.ts` and `e2e/crm-landing-once.spec.ts`.
- P2. `unavailableAction` gives "Check again" only to a key that Zoho
  turned off and that a run of one key accepts (`isHoldable`). A missing
  scope gets "Connect again", which opens Setup and sync. A turned-off step
  key, such as `deal_contacts`, gets no button.
- At phone width, `PhoneSort` sorts the cards with a `SelectButton` and one
  direction button.
- The second row of the filter bar also opens when a hidden filter comes
  in after the bar mounted (`moreOpenAfter`).
- `records` of Leads counts an open lead only (`core.OPEN_LEAD_SQL`),
  because the default list hides a converted lead.

**CRM-Q18 · One plan.** The spec audit of 2026-10-16 found that rows of
versions do not fit the unique indexes of `crm_field_rules` under R6. So the
versions live in a new table, and `crm_field_rules` stays the live set. It
ships in three slices.

**Design (2026-10-16).**

- A new tenant table `crm_mapping_plans` holds the versions of the plan of
  each org. Each row has a version number, a state, a JSON snapshot of the
  rules, and who made and approved it, and when.
- The states are `draft`, `approved` and `superseded`. One version at most
  is `approved` for each org.
- `crm_field_rules` stays the live set, and its two indexes do not change.
  A draft never writes a row with `status = 'approved'`.
- An approve writes the snapshot into `crm_field_rules` in one transaction.
  A rule that exists keeps its row and its id. A rule that leaves the plan
  gets `status = 'rejected'`, so the sync undoes it through the path it has
  today.
- "Go back" rolls forward. It approves a new version N+1 with the content of
  version N-1.
- In this ticket each rule of a snapshot has the kind `field`. CRM-Q20 adds
  the other kinds of §18.9.3 to the snapshot only.
- The first read of the plan of an org builds version 1 from its approved
  rules. The migration writes no data.
- The rows with the status `proposed`, `rejected` or `stale` stay as they
  are. They are not in a snapshot.
- The approve and reject of one rule (`PATCH /crm/field-rules/{id}`) stay.
  Each one also writes a new approved version, so the history stays whole.
  The CRM-Q7b proposer still writes `proposed` rows.

**CRM-Q18-1 · The backend.** Done when:

1. A migration (276 on 2026-10-16, next free at build time) adds
   `crm_mapping_plans`, with FORCE RLS. It is expand-only, and it passes
   `test_tenant_coverage.py`. A partial unique index allows one `approved`
   version for each org.
2. `GET /crm/mapping/plans` lists the versions. The first call for an org
   builds version 1 from its approved rules.
3. `POST /crm/mapping/plans` makes a draft from the approved version and a
   list of changes. A draft changes no row of `crm_field_rules`.
4. `POST /crm/mapping/plans/{version}/approve` approves a draft, in one
   transaction, as the design says.
5. `POST /crm/mapping/plans/{version}/restore` approves a new version with
   the content of an older one.
6. A per-rule PATCH writes a new approved version.
7. Each route is for an admin in Mirror mode. The org comes from the server.
8. R8 tests prove each item. They prove that a draft changes nothing in the
   sync. They prove that a restore undoes a rule through the existing path.
   They
   prove that the ids of kept rules do not change, and that orgs stay apart.

Built as (2026-10-16): migration 277 adds `crm_mapping_plans`.
`routes/crm/mapping_plans.py` holds the four routes, and its `commit` is the
one approve. `POST /crm/field-rules` and the PATCH call it too. A reject of a
rule that is not approved writes no version. A draft approves only while it
is built on the approved version, else 409 `plan_moved`. When the sync makes a
rule stale, the next plan read or change writes a new approved version by
`system`. Fence: `tests/unit/test_crm_map_plan_r8.py`.

Fix round (2026-10-16): `GET /crm/mapping/plans` lists the versions with
`rule_count` and no snapshot. `GET /crm/mapping/plans/{version}` returns one
snapshot, and CRM-Q18-2 reads it. The approve and the sync's `mark_stale` lock
the rule rows through `core.FIELD_RULE_LOCK_SQL`, in one order. A PATCH takes
that lock before it holds one row. `commit` locks the rows before it reads the
profile. A deadlock is a 409 `plan_busy`, and a retry is safe.

**CRM-Q18-1b · Two deadlocks of the plan lock (2026-10-16).** The
re-verifier of CRM-Q18-1 made both happen on a real database. Each one is a
40P01 that no route maps, so the member gets a 500.

**(a) Two orders of one key.** `core.FIELD_RULE_LOCK_SQL` sorts by
`entity, field_api_name` in the collation of the database. The proposer
(`suggest_field_rules`, `routes/crm/field_rules.py` near line 951) writes in
the order of Python `sorted(..., key=field_api_name)`. That is code-point
order. The two orders differ: `Linked_Account` and `LinkedIn_URL` change
places. So the proposer and an approve, or `mark_stale`, can wait in a cycle.

**(b) The start over deletes in the reverse order.** An approve locks the
plan rows first (`mapping_plans._LOCK_SQL`), then the rule rows.
`core.RESET_TABLES` deletes `crm_field_rules` before `crm_mapping_plans`.
`settings._RESET_DELETES` does the same.

Done when:

1. `core.FIELD_RULE_LOCK_ORDER` sorts each of its two columns with
   `COLLATE "C"`. Python sorts a `str` by code point, and `"C"` sorts UTF-8
   text in the same order. So the database and the code agree on each
   collation.
2. One helper in `routes/crm/core.py` gives the Python sort key of a rule,
   `(entity, field_api_name)`. Each writer of more than one rule row in one
   transaction uses it. Today that is the proposer, and the inserts of
   `mapping_plans._write_live_set`.
3. The proposer calls `mapping_plans.lock_rules(db)` first in its tenant
   session, before its first write. The PATCH does the same today
   (`field_rules.py` near line 526).
4. The proposer maps a 40P01 or a 40001 to the 409 `plan_busy` through
   `_db_conflict`, as the POST and the PATCH do.
5. `core.RESET_TABLES` and `settings._RESET_DELETES` delete
   `crm_mapping_plans` before `crm_field_rules`. A unit test asserts that
   order in both tuples.
6. R8 tests in `test_crm_map_plan_r8.py` show each deadlock red on the code
   of today, and then green. The test of (a) first asserts that the database
   sorts `Linked_Account` and `LinkedIn_URL` apart from Python, so it cannot
   pass by luck. The test of (b) runs a start over beside an approve.
7. No migration. The collation is in the query, not on the column.

The proposer stays until CRM-Q20 item 9 removes it. Items 1 and 2 still bind
each later writer of rule rows.

Files: `routes/crm/core.py`, `routes/crm/field_rules.py`,
`routes/crm/mapping_plans.py`, `routes/crm/settings.py`,
`tests/unit/test_crm_map_plan_r8.py` and `tests/unit/test_crm_reset_r8.py`.
Gate: AGENT-SAFE. Size: S. Waits for: CRM-Q18-1 (merged, #1094). Verify with
the CRM-Q18 command below, with `tests/unit/test_crm_reset_r8.py` added to
it.

Built as (2026-10-16): `core.FIELD_RULE_LOCK_ORDER` is
`entity COLLATE "C", field_api_name COLLATE "C"`. The helper is
`core.field_rule_key(entity, field_api_name)`. The proposer and step 2 of
`mapping_plans._write_live_set` sort by it. The proposer calls
`mapping_plans.lock_rules` first in its write session, and `_db_conflict` maps
its 40P01 or 40001. In both start-over lists, `crm_mapping_plans` now comes
before `crm_field_rules`. The two deadlock tests of `test_crm_map_plan_r8.py`
were red on the code before the fix. A second session takes the lock of the
approve while the proposer or a start over is in its transaction. The order
test of both lists is in `test_crm_reset_r8.py`. No migration.

**CRM-Q18-2 · The Field map screen.** It waits for CRM-Q18-1. The Field map
card shows the approved version and a draft. It approves a draft with one
action, and it goes back to the version before.

Done when (added 2026-10-16):

1. `lib/api.ts` gets one call for each route of CRM-Q18-1: the list, one
   version, a draft, the approve and the restore. `lib/fieldMap.ts` holds
   their types.
2. The card (`FieldMapCard.tsx`) names the approved version, who approved it
   and when. It reads `GET /crm/mapping/plans`, which holds no snapshot.
3. A change on the card makes a draft through `POST /crm/mapping/plans`. It
   changes no live rule. The card marks the draft as not applied, and shows
   its changes against the approved version.
4. One button approves the draft. A 409 `plan_moved` says that the map
   changed, reads the plan again, and drops the old draft. A 409
   `plan_busy` tries once more, then asks the admin to try again.
5. "Go back" approves the content of the version before, through
   `POST /crm/mapping/plans/{version}/restore`. It asks the admin to
   confirm, and it names the date of that version.
6. A history lists the versions with `rule_count`, state and time. A version
   opens its rules (`GET /crm/mapping/plans/{version}`), read only.
7. The approve and the reject of one rule stay as today. The server writes
   a new version for each one (CRM-Q18-1 item 6).
8. No engine word shows: no "snapshot", no "superseded" and no version
   number such as "v1". A member who is not an admin, and a Native CRM, see
   no card.
9. `vitest` tests cover items 3 to 6 and item 8, with the API faked. The
   test of item 8 finds no engine word, and no card for a member who is not
   an admin or for a Native CRM.
10. The `visual-review` skill checks the card in light mode, compact density,
    a changed accent and 375 px.

Files: `components/FieldMapCard.tsx`, `lib/fieldMap.ts`, `lib/api.ts` and a
new test file under `components/`. Gate: AGENT-SAFE. Size: S. Waits for:
CRM-Q18-1 (merged). Build it after CRM-Q18-1b, so a 409 `plan_busy` is the
answer that the card meets.

**Built as (2026-10-16).** No migration and no flag. The card reads only the
routes of CRM-Q18-1, and those routes stay behind `CRM_MIRROR`.

- `lib/fieldMap.ts` holds the types and the rules. `openDraft` is the newest
  draft whose base is the version in use. The card drops a draft on an older
  base, because the gateway refuses its approve.
- A pick by hand ("Map") calls `addToDraft`. It posts the changes of the open
  draft and the new change, so one draft holds each pick. A pick of the column
  in use sends no request. `POST /crm/field-rules` has no caller on the card
  now.
- The card finds the changes of a draft from the rules of two versions:
  the version in use and the draft. So a reload shows the same draft.
- `runPlanWrite` runs an approve or a restore. A 409 `plan_busy` waits 1 s and
  runs it again one time. A second `plan_busy` and a `plan_moved` keep their
  sentence on the card. `approveDraft` and `goBack` read the plan again after
  each result.
- "Go back" restores the newest version in the state `superseded`, by the time
  of its approve. `ConfirmDialog` asks first and names that date.
- The history lists each version. The card draws `approved` as "In use",
  `superseded` as "Earlier", the open draft as "Draft, not applied", and an
  older draft as "Draft, not used". "Show rules" reads one version.
- A version that the sync approved names "the sync, after a change in Zoho".
- The approve and the reject of one rule stay on `PATCH /crm/field-rules`.
  Each write drops every key of the card, so the history reads again.
- Fence: `components/fieldMapPlan.test.ts`, 41 tests. 12 mutations, one for
  each key rule, each turned it red.
- The `visual-review` rig captured the card with stubbed data. It covered
  dark and light mode, compact and comfortable density, a violet accent, and
  1920, 1440, 1280, 390 and 375 px, and also the Go back question. One defect
  showed at 375 px: the rule count of a history row stood alone on a line. The
  row is now one text run.

Not in this slice:

- The admin cannot discard a draft. No route deletes a draft. A later pick of the
  same field replaces its change, but a new field stays in the draft until an
  approve.
- A per-rule approve or reject while a draft is open moves the version in
  use. The card then drops the draft with no sentence.
- The card still shows the confidence of a proposal ("62% sure").
  §18.9.2 asks for no confidence number on screen. CRM-Q7a's fence holds the
  label, so CRM-Q20 removes it with the proposer.

**CRM-Q18-3 · A column that is empty opens.** It waits for migration 274
(CRM-Q17a-1). Done when:

1. At approve time, a fixed column also opens to a rule when its fill is 0.
   The fill comes from `crm_field_fill`, with `total` above 0. No fill row keeps
   the column closed.
2. A rule that this opened never goes stale only because its standard field
   is on a layout. The value of the fixed map still wins where Zoho fills
   it.

Items added after the code check of 2026-10-16. Item 2 needs a mark on the
rule. Once the rule fills its column, the fill is no longer 0, so the code
cannot find out later that a 0 fill opened it.

3. "Fill is 0" means that the key is in `fill_rank.empty_columns` of the
   entity, the one gateway function. Stale numbers give `[]`, so a stale
   entity opens no fixed column. With CRM-Q17a-1b, a key that is still empty
   counts. A fixed column with no fill row stays closed.
4. The open rule has one home for the target list, the proposer and the
   approve: `_targets` and `_check_legal` in `routes/crm/field_rules.py`,
   and `mapping.rule_problem`. The empty columns go in as an argument, so
   the functions of `mapping.py` stay pure.
5. A migration (next free number at build time) adds
   `crm_field_rules.opened_empty BOOLEAN NULL`. It is expand-only (R6). An
   approve that opens a column by item 1 sets it on the row of that rule.
6. `core.FIELD_RULE_LOCK_SQL` reads `opened_empty`. `mark_stale`
   (`crm_sync/field_rules.py`) passes it to `mapping.rule_stale_reason`,
   which then never gives `RULE_STANDARD_FIELD_USED` for that rule. The
   other two reasons still apply.
7. A restore, a draft approve or a park of an opened rule goes through
   `mapping_plans.commit` and `_checked`. The fill of its column is no longer
   0 then, so `_check_legal` would give a 422. So each `field` item of a
   snapshot carries `opened_empty`, through `PlanRule.as_json` and
   `_rule_of`. `_checked` skips the empty test for an item that carries it
   as true. A `change_rule` put with a new `target_column` clears
   `opened_empty`, on the item and on the row, so the empty test runs again
   for the new column.
8. `mapping.apply_field_rules` applies a rule only where the fixed map gives
   NULL. A unit test proves that a value of the standard field from Zoho
   still wins on an opened column.
9. R8 tests in `tests/unit/test_crm_field_rules_r8.py` prove five cases. A
   fixed column that is empty opens. A stale entity opens none. An opened
   rule does not go stale for its layout. A restore of an opened rule gives
   no 422. An org outside `CRM_FILL_RANK_ORGS` opens none.

Files of CRM-Q18-3: a migration in `infra/postgres/`, `routes/crm/core.py`,
`routes/crm/field_rules.py`, `routes/crm/mapping_plans.py`,
`crm_sync/field_rules.py`, `crm_sources/zoho/mapping.py` and
`tests/unit/test_crm_field_rules_r8.py`.

Gate of CRM-Q18-3: AGENT-SAFE. Size: S. Waits for: CRM-Q17a-1 (merged) and
CRM-Q18-1b, because both edit `core.FIELD_RULE_LOCK_SQL`. CRM-Q17a-1b makes
it useful for an entity that is stale most of the day.

Files: `infra/postgres/`, `routes/crm/field_rules.py`,
`routes/crm/mapping_plans.py` (CRM-Q18-1 made it), `crm_sync/field_rules.py`,
`crm_sources/zoho/mapping.py` (CRM-Q18-3 only), and
`FieldMapCard.tsx` (CRM-Q18-2 only). CRM-Q18-3 also adds a migration and
edits `routes/crm/core.py`.

Verify CRM-Q18 with `uv run pytest tests/unit/test_crm_field_rules.py tests/unit/test_crm_field_rules_r8.py tests/unit/test_crm_field_map_ai.py tests/unit/test_crm_upsert_from_source_fence.py tests/unit/test_crm_map_plan*.py -q`
on the R8 database, with no test skipped.

**Built as (2026-10-16).** Branch `crm-q18-3-fill`, migration 280. No flag of
its own: a fixed column opens only for an org on `CRM_FILL_RANK_ORGS`.

- Migration 280 adds `crm_field_rules.opened_empty BOOLEAN NULL`, with no
  default. NULL means false. It is expand-only and changes no row.
- `mapping.rule_problem` and `mapping.legal_columns` take the empty keys as
  the argument `empty`. A fixed column in `empty` opens, also when the layouts
  are not read yet. The test of the type still applies. `mapping.opened_by_empty`
  is true only when `empty` opens a column that the layouts keep closed.
  `mapping.rule_stale_reason` takes `opened`.
- `field_rules._empty` reads `fill_rank.empty_columns` in the tenant session
  of the route. The GET, the POST, the approve of the PATCH, the proposer
  and `mapping_plans.commit` call it. `_check_legal` returns the mark.
- An item that carries the mark keeps it, also when the layouts open its
  column later. The test of the type and "the field is gone" still apply.
- `mapping_plans._put_rule` is the one rule of a put. On the same column the
  item keeps its mark. A new column clears it, and `_checked` then runs the
  empty test again. The draft route uses it too.
- A reject leaves the mark on the rejected row. A later approve of that row
  runs the empty test again, because the rule left the snapshot.
- Fences: 9 unit tests in `test_crm_field_rules.py` and 7 R8 tests in
  `test_crm_field_rules_r8.py`. 17 mutations, one for each key rule,
  each made a fence fail.

Not in this slice: the Field map card shows no sign that an empty fill
opened a column. `FieldMapTarget` has no field for it.

**CRM-Q19 · Executor.** Done when:

1. Each transform (`copy`, `cast`, `value_map`, `normalize`, `coalesce`,
   `link`, `owner`) is a pure function with its own unit test.
2. The sync applies the approved plan through the executor, and no other
   path maps a value.
3. `POST /crm/mapping/preview` applies a draft to up to 200 sampled records
   in memory. It returns the records as the board would draw them, and the
   count of values that did not map. It writes nothing.
4. A value that no rule maps is counted on the Sync health card.

**CRM-Q19, the missing items (2026-10-16).** The list above is not
dispatchable as it stands, for four reasons.

- It has no Files line and no verification command.
- Item 2 can mean that the fixed map (`mapping.map_record`) moves into the
  executor. That is an L, and nothing asks for it.
- A snapshot holds only the kind `field` until CRM-Q20 (CRM-Q18 design). So
  five of the seven transforms have no rule that calls them.
- Item 4 names no count key.

The narrowed contract replaces items 1 to 4 above. Done when:

1. A new module `crm_sync/executor.py` holds `copy` and `cast` as pure
   functions, each with a unit test. They call
   `mapping.coerce_target_value`, so no second rule of coercion exists.
2. Item 2 means the value of a RULE. The fixed map stays in
   `mapping.map_record`. `mapping.apply_field_rules` and
   `field_rules.backfill_batch` call the executor for a `field` rule. A
   source fence test proves that no other code coerces a rule value.
3. `value_map`, `normalize`, `coalesce`, `link` and `owner` move to
   CRM-Q20-1, which adds the kinds of rule that call them. CRM-Q19 does not
   build them.
4. `POST /crm/mapping/preview` takes the version of a draft. It reads up to
   200 records of each entity of the draft, the lowest ids, in the tenant
   session. It applies the draft in memory and returns the rows in the shape
   of the list route of the entity.
5. The preview writes nothing. An R8 test proves that no row of any table
   changes.
6. The preview counts each value that a rule could not cast, by entity and
   target column. It names no value.
7. Each run counts the same values under the count name `unmapped` of the
   entity. Sync health passes it through `last_run`, so
   `GET /crm/sync/health` keeps its shape. The card shows it on the entity
   row.
8. The route has the guards of `routes/crm/mapping_plans.py`: an admin, in
   Mirror mode.

Files: a new `crm_sync/executor.py`, `crm_sources/zoho/mapping.py`,
`crm_sync/field_rules.py`, `crm_sync/engine.py`,
`routes/crm/mapping_plans.py`, `routes/crm/sync.py`, `SyncHealthCard.tsx`,
and the new tests `test_crm_executor.py` and `test_crm_map_preview_r8.py`.
Gate: AGENT-SAFE. Size: M. Waits for: CRM-Q18-1b and CRM-Q18-3. CRM-Q18-3
also edits `mapping.apply_field_rules` and `crm_sync/field_rules.py`. Verify
with the CRM-Q18 command and the two new suites, with no test skipped.

**Built as (2026-10-16).** Branch `crm-q19-executor`, on `crm-batch-m`. No
migration and no flag.

- `crm_sync/executor.py` holds `copy` and `cast`. Each one returns an
  `Outcome`: the column value and an `unmapped` mark. Both call
  `mapping.coerce_target_value`.
- `copy` fills a `TEXT` column only, and it raises for any other type.
  `cast` turns the value into the type of the column, inside its limits.
- A `field` rule names no transform. `transform_of` gives `copy` for a
  `TEXT` column and `cast` for each other type.
- A value is `unmapped` when the source holds data and the transform gives
  NULL. The test of data follows `fill.FILLED_SQL`, so a blank, `[]`, `{}`
  and `false` are never `unmapped`.
- `executor.apply_rules` holds the one rule "only where the fixed map gives
  NULL". `mapping.apply_field_rules` calls it, and `map_record` keeps the
  columns that did not map in `Mapped.unmapped`.
- `field_rules.backfill_batch` runs `executor.run` on each value. It now
  returns a `Batch`, which also counts the values that did not map.
- The source fence reads each file of the gateway. Only the executor, and
  `mapping.coerce_target_value` itself, may name the coercion.
- Each run counts `unmapped` for each entity, from `map_record` and from
  each backfill batch. Sync health passes the count through `last_run`, and
  the card shows it in a "Not mapped" column.
- `POST /crm/mapping/preview` takes `{"version": n}`. A version that is not a
  draft is a 409 `not_draft`, and an unknown version is a 404.
- The route reads the entities of the draft and of the live rules. For each
  one, it reads up to `PREVIEW_ROWS` (200) mirrored rows, the lowest ids,
  with the join of the list route.
- `executor.preview_record` first sets each rule column back to the value of
  the fixed map. A free column, and a fixed column that a live rule fills,
  start at NULL. Then the draft applies through `apply_rules`.
- The rows go through `row_to_dict` and the three attach steps of the list
  route. Each entity carries `unmapped`: a count for each target column of
  the draft, and no value.
- The route runs `SET TRANSACTION READ ONLY` first, and it takes no plan
  lock. So it builds no version and follows no live set.
- Fences: 25 unit tests in `test_crm_executor.py`, 10 R8 tests in
  `test_crm_map_preview_r8.py`, and 2 tests in `crmQ9.test.ts`. 20
  mutations, one for each key rule, each made a fence fail.

Not in this slice:

- A live rule on a fixed column that an empty fill opened (CRM-Q18-3) can
  share the column with a later value from Zoho. The stored row cannot tell
  the two apart, so the preview shows the value of the draft there.
- The preview does not compute `lead_name` again. The backfill does not
  compute it either, so the board shows the same name after an approve.
- No screen calls the preview yet. CRM-Q20-2 draws it on the panel.
- `value_map`, `normalize`, `coalesce`, `link` and `owner` are CRM-Q20-1
  (item 3). Each one joins `executor.TRANSFORMS` under its word.
- The executor imports the Zoho mapping module. A second source (CRM-Q22)
  moves `RuleTarget` and the coercion to a module that names no source.

**CRM-Q20 · The pipeline and the suggestion.** Done when:

1. The pipeline runs the six steps of §18.9.4. A scripted fake of `decide`
   tests each step.
2. An unchanged schema makes no decide call. A run stops at its token cap and
   keeps a draft.
3. In `shadow`, the agreement count is logged, with no tenant text.
4. `evals/crm_mapping/` holds synthetic CRM schemas with expected answers,
   and passes in `--scripted` mode in CI.
5. An empty core slot with a sure candidate shows the suggestion to an
   admin, in its empty state. An example is "Preview Commercials as Deals". A
   member sees why the slot is empty, and no suggestion.
6. The panel shows three facts and the preview of CRM-Q19 on the real board
   card. It also shows at most 3 checks, and "What changes". One action
   approves it.
7. An approved overlay has Undo in a toast and in Settings → Suggestions.
   Undo is exact, because no record moved.
8. No confidence number and no engine word shows on a screen.
9. The CRM-Q7b route and its proposer are removed.

**CRM-Q20, the missing items (2026-10-16).** The list above is not
dispatchable as it stands, for three reasons.

- §18.9.5 says that the three `crm.map_*` features join `FEATURES`.
  CRM-Q26 found that `FEATURES` is the email set, which two email suites pin,
  and it made `CRM_FEATURES`. So the three features join `CRM_FEATURES`,
  `REGISTERED` and `ON_FEATURES`, and `CRM_DECIDE_ORGS` gates them (CRM-Q26
  items 1 and 2).
- Its size is M + M with no split.
- It has no Files line.

**The three new kinds of rule (2026-10-16).** CRM-Q18 says that CRM-Q20 adds
kinds to the snapshot. These are the kinds. Each one names a generic module
(`module`, its API name) and an empty core slot (`slot`, one of `company`,
`contact`, `lead` and `deal`). `mapping_plans.split_rules` keeps an item of
another kind in `others` as it is. So the code of CRM-Q18-1 stores them with
no change.

| Kind | Feature | The snapshot item | Transform in `crm_sync/executor.py` |
|---|---|---|---|
| `role` | `crm.map_role` | `{"kind": "role", "slot": "deal", "module": "Commercials", "profile_version": 12}` | None. It names the module that plays the slot |
| `target` | `crm.map_target` | `{"kind": "target", "slot": "deal", "module": "Commercials", "target": "amount", "fields": ["Value"], "transform": "cast"}` | One of `copy`, `cast`, `normalize` (email, phone), `coalesce` (two or more `fields`), `link` (a lookup to a parent) and `owner` (the owner email) |
| `stage` | `crm.map_stage` | `{"kind": "stage", "slot": "deal", "module": "Commercials", "field_api_name": "Status", "values": {"Won": "won", "Lost": "lost", "Open": "open"}}` | `value_map` |

Rules of the kinds:

1. A `target` or a `stage` item is legal only beside an approved `role` item
   of the same slot and module.
2. `target` names a column of `FIELD_RULE_TARGETS` for the entity of the
   slot, or `name`. `transform` is one word of the table.
3. A `stage` value maps to `won`, `lost` or `open`. A value with no entry
   gets no stage. CRM-Q20-1 item 9 counts those values, and CRM-Q20-3 shows
   them in a lane of their own.

**The read path of an approved overlay (option A of the re-audit,
2026-10-16).** No record moves, and no core reader changes. For example,
Commercials plays Deals.

1. `GET /crm/mode` (`routes/crm/settings.py`) gains `overlays`, by slot: the
   API name of the module of each approved `role`. Each member can read it.
   With no approved `role`, the body has no `overlays` key.
2. With an approved `role`, the rail row of the slot (`CrmRail.tsx`) opens
   the `module` tab with `?module=<ApiName>`. It keeps the label of the
   slot, for example "Deals".
3. That tab is the list of the module as it is today: `ModuleList.tsx` and
   the shared `RecordList`, through `GET /crm/modules/{module}/records`
   (`list_module_records`, `routes/crm/modules.py`). A row opens
   `ModuleRecordSheet.tsx`.
4. There is no projection into the row shape of the core entity, no
   overlaid board, no row bound and no filter in memory.
5. Each core reader stays as it is: `records.list_query`, the export,
   `GET /crm/aggregate`, the search of Cmd-K, the feed kinds, the
   next-activity chips, the related lists and the agent tools. They read the
   core table of the slot.
6. Undo approves a version with no `role` item for the slot. The rail row
   then opens the core list again.

**CRM-Q20-3 · The overlay reaches the readers (specified 2026-10-17).**
§18.13.5 and §18.13.6 hold its contract, in two slices: CRM-Q20-3a (the
aggregate and the AI tools) and CRM-Q20-3b (the overlaid board). They
cover the three points of the stub of 2026-10-16: each core reader, the
lane order, and the "Unsorted" lane.

**Which mode gates the run.** Each kind has its own feature. The CRM-Q20-1
run starts when at least one of the three is `shadow` or `on`, for an org in
`CRM_DECIDE_ORGS`. It asks only the questions of a feature that is not
`off`.

- In `shadow`, a feature asks only questions whose answer the org already
  holds (§18.9.5). It logs the agreement count and writes no draft.
  `crm.map_target` asks which field fills a standard column that is filled.
  `crm.map_stage` asks about the core statuses that Zoho marks won or lost.
- `crm.map_role` has no `shadow` questions. In `shadow` it is a smoke check
  only: it runs steps 1 to 3 of §18.9.4, logs the count of empty slots and
  sure candidates, and makes no `ask` call.
- In `on`, a feature writes its items into the one draft of the run. A draft
  never holds an item of a feature in `shadow`.

It ships in two slices.

**CRM-Q20-1 · The pipeline, backend.** Done when items 1 to 4 above are
true, and:

1. A new module `crm_sync/map_pipeline.py` holds the six steps. It calls
   `decide_features.ask()` once for each entity, with `module_slug="crm"`.
   `ask()` does not check the mode. So the pipeline calls
   `decide_features.mode_for` for each of the three features first, and
   skips each question of a feature that is `off`. A test proves that an org
   outside `CRM_DECIDE_ORGS` makes 0 `ask` calls.
2. The payer is the `connected_by` member of the Zoho connection. That
   member must be an active member of this org (`my_day_loop.departed`), as
   CRM-Q26 item 7 says. Else the run skips, logs a count and spends nothing.
3. The run writes a draft through `routes/crm/mapping_plans.py`, never a
   live rule. The draft holds the new kinds of rule, beside `field`.
4. The run starts after a sync run, outside the run lock, as
   `scheduler.start_labels` does. It runs only for an org whose mode is
   `shadow` or `on`.
5. The token cap of item 2 above is a constant, and the estimate of each
   state (`kb_index.chunk.estimate_tokens`) counts against it. The decide
   client returns no `usage`.
6. `crm_sync/executor.py` gains `value_map`, `normalize`, `coalesce`,
   `link` and `owner`, each a pure function with a unit test. They come
   from CRM-Q19. The three kinds above call them, and no other code does.
7. The pipeline writes the three kinds as the table above shows. A test
   with a scripted fake of `decide` proves each mode of each feature.
8. `mapping_plans.commit` enforces rule 1 of the kinds. It gives a 422 for a
   `target` or a `stage` item with no approved `role` item of the same slot
   and module. A test proves it, also for a restore.
9. The run counts the stage values with no entry, from the distinct values
   of the module's stage field in `crm_module_records`. It stores the count
   with the draft. The panel of CRM-Q20-2 shows it.
10. The cursor row `zoho:map_pipeline` (`crm_sync_cursors`, no migration)
    keeps the hash of the schema of each module, under `schema`. A run in
    `shadow` writes it too. A test proves that a second run on the same
    schema makes 0 `ask` calls.

**Post-flip check (OWNER-GATE), not part of the build.** After the owner
flips one org, the probe of §18.9.4 runs once on that org: 1 question
against 16 questions on one state. Its result goes into this section. The
probe spends the org's credits, so an agent prepares it and stops.

Files: `gateway/decide_features.py`, a new `crm_sync/map_pipeline.py`,
`crm_sync/executor.py`, `crm_sync/scheduler.py`,
`routes/crm/mapping_plans.py`, a new `evals/crm_mapping/` and
`tests/unit/`. Gate: AGENT-SAFE to build. Size: M. Waits for: CRM-Q19.

**Built as (2026-10-16).** Branch `crm-q20-1-ai-mapping`, on the Batch M
branch. No migration. Dark until the owner flips `CRM_DECIDE_ORGS` and a
`crm.map_*` mode.

- `crm.map_role`, `crm.map_target` and `crm.map_stage` join `CRM_FEATURES`,
  `REGISTERED` and `ON_FEATURES`, and not the email `FEATURES`. Each starts
  `off`.
- `crm_sync/map_pipeline.py` holds the six steps. `modes_now` calls
  `mode_for` for each feature. A feature that is `off` builds no question.
- `Pipeline` is pure but for two callables: a `Source` that reads the
  samples on demand, and an asker. The eval drives the same class with a
  scripted asker.
- One `decide_features.ask` goes out for each entity, with `module_slug="crm"`
  and the `connected_by` member as a proven member. The payer check is the
  one of CRM-Q26 (`note_labels._member` and `_member_left`), and it runs
  before the first request only. A run with nothing to ask checks no payer.
- Step 3 answers at 0 tokens: a module named like the slot, a display field,
  one field of 90% email, phone or URL shape, an exact name, and the stage
  names Won and Lost. A module with 0 records is never a candidate. A field
  with 0% fill is never offered.
- A first question offers at most 40 candidates (`MAX_CANDIDATES`), the most
  filled first. A re-ask offers the top 4 options of the first answer and
  `none` (`REASK_OPTIONS`). Its state holds only those candidates, with 5
  masked samples each. A person's email, phone or name goes as its class.
- An answer is sure at 0.75 or more, with its top two 0.15 apart or more.
  An answer that stays unsure makes no item. One module that two answers
  name plays neither slot.
- The caps are constants: `TOKEN_CAP` 20,000 estimated input tokens for
  each run (`kb_index.chunk.estimate_tokens`), `RUN_REQUESTS` 12, and
  `DAILY_REQUESTS` 40 for each org and UTC day in Redis, counted before each
  request goes out. Past a cap the run stops and keeps a draft of each key
  it finished.
- The cursor row `zoho:map_pipeline` keeps `schema` (a hash of each key:
  `slots`, `module:<ApiName>` and `core:<slot>`) and `items` (the items
  that each key found). The hash holds the mode of each feature, so a
  change of mode asks once more. A key that did not finish keeps its old
  hash. An approve changes no hash, so it costs no new question.
- `executor.py` gains `value_map`, `normalize`, `coalesce`, `link` and
  `owner`. `run_target` and `run_stage` run the items of the kinds, and no
  other code names the five. `slot_target`, `target_problem` and
  `stage_problem` hold rules 2 and 3.
- `mapping_plans.check_kinds` holds rules 1 to 3 and a duplicate check.
  `commit` calls it first, so a draft approve, a restore and a per-rule
  change each give 422 `role_missing`, `bad_target` or `bad_stage`.
  "Beside an approved `role`" reads as: the role is in the snapshot that
  the commit approves.
- `mapping_plans.write_draft` merges the items into the approved version
  (`merge_kinds`), checks them, and writes one draft by `suggestion`. It
  writes nothing when the items change nothing, or when the newest draft of
  the pipeline on the approved version holds the same items.
- A `target` item carries `unmapped`, the count of sampled values that the
  executor could not map (step 6). A `stage` item carries `unsorted`, the
  count of distinct stage values in the records with no entry (item 9).
- An approved target or stage of a module asks nothing again. A new stage
  value is CRM-Q22.
- `scheduler.start_mapping` starts the run after `engine.run_org` and after
  the run of `spawn`, outside the run lock, one at a time for each org.
- Fences: 65 hermetic tests in `test_crm_map_pipeline.py`, 9 R8 tests in
  `test_crm_map_pipeline_r8.py`, and 9 new tests in `test_crm_executor.py`.
  27 mutations, one for each key rule, each made a fence fail.

**The cost for DEWiN (estimated, `evals/crm_mapping --scripted`).** The eval
has DEWiN's shape: 17 generic modules, Accounts and Deals turned off, and
Commercials, Quotes and Sales Orders with 0 records. In `on`, the first
setup asks 7 questions in 3 requests, about 2,700 estimated input tokens:
1 role request with 2 questions, 1 target request with 4, and 1 re-ask. In
`shadow`, it asks 6 target questions in 2 requests, about 900 tokens. A
second run on the same schema asks nothing. The measured count needs the
post-flip probe and a join of the request ids to `usage_event`.

Not in this slice:

- Rule 2 names no `amount`, no owner and no parent link. So the pipeline
  writes no `link`, `owner` or `amount` item, and step 3 gives no "one
  currency field fills `amount`". It writes no `coalesce` item either: no
  step picks two fields. The executor runs each of them for an item that
  names it. **Open (owner):** may rule 2 add `amount` for the Deals slot,
  the owner and the parent link?
- The pipeline draft is the open draft of the Field map card
  (`lib/fieldMap.ts` `openDraft`). Since the CRM-Q20-2 fix round, each new
  draft builds on the open draft (`mapping_plans.open_draft`), the one of
  the pipeline and the one of a pick by hand. So a pick by hand joins the
  suggestion, and a suggestion keeps the picks by hand. The card draws the
  `role`, `target` and `stage` items of a draft.
- An undo that approves a version with no role leaves the cached items of
  the run. CRM-Q20-2 records each Undo and each dismiss in the cursor row
  `zoho:map_dismissed`, so the next run with the same schema does not offer
  the module again.

**CRM-Q20-2 · The suggestion, the panel, the overlay and Undo.** Done when
items 5 to 9 above are true, and the read path of an approved overlay works
as written above (option A). Settings → Suggestions is one entry of
`lib/settingsSections.ts`, the one list of CRM-C1. A test proves that each
core reader of item 5 of the read path gives the same answer with and
without an approved `role`.

Files: `routes/crm/field_rules.py` (item 9 removes
`POST /crm/field-rules/suggest`), `routes/crm/settings.py` (`overlays` on
`GET /crm/mode`), `lib/fieldMap.ts`, `lib/api.ts`, `lib/modeContext.ts`,
`lib/settingsSections.ts`, `CrmRail.tsx`, `FieldMapCard.tsx`, the empty
state of `RecordList.tsx`, the Suggestions card in `SettingsCards.tsx`, and
their tests. Gate: AGENT-SAFE. Size: M. Waits for: CRM-Q20-1.

**Built as (2026-10-17).** Branch `crm-q20-2-suggestions`, on the Batch M
branch. No migration and no flag of its own.

- **The suggestion.** `routes/crm/suggestions.py` serves
  `GET /crm/mapping/suggestions`, for an admin in Mirror mode. A suggestion
  is a `role` of the open draft for a list with no approved role. Its
  module must be mirrored, its list must hold no mirrored record
  (`map_pipeline.slot_empty`), and the admin must not have dismissed it on
  the schema of today.
- **One slot at a time.** `POST /crm/mapping/suggestions/{slot}/approve`
  takes the items of one slot and module from the draft, and approves them
  through `mapping_plans.commit`. Undo (`.../undo`) approves the version in
  use with no item of the slot. Each one then moves the open draft onto the
  new version (`mapping_plans.carry_draft`), so a pick by hand stays.
- **Dismiss.** `.../dismiss` and Undo record the slot, the module and the
  schema hash of the roles in the cursor row `zoho:map_dismissed`. It is a
  row of its own, because the run writes `zoho:map_pipeline` whole and
  would drop an entry that an admin wrote while it ran. The run then offers
  the module again only after the schema changes. A dismiss that leaves the
  draft with nothing in it deletes that draft.
- **The preview.** `POST /crm/mapping/preview` takes `slot`. It then reads
  up to `PREVIEW_ROWS` records of the module, the lowest ids, through
  `executor.run_target` and `executor.run_stage`. It runs in the same READ
  ONLY transaction, and the body of CRM-Q19 has no `overlay` key.
- **The overlay (option A).** `GET /crm/mode` serves `overlays` by slot.
  `mapping_plans.approved_overlays` reads the approved version with the org
  in the predicate and through RLS. It names only a module that the bound
  org mirrors (`modules.mirrored_modules`). The rail row of the list keeps
  its label and opens `?tab=module&module=<ApiName>`. The module's own row
  leaves the group. No core reader changed.
- **The screens.** An admin's empty list shows "Preview Commercials as
  Deals" (`SlotSuggestion`). A member's empty list says that Zoho sent no
  records, when no filter is on. The panel shows three facts, real records,
  at most three checks and "What changes", with one action. A use shows
  Undo in its toast. Settings → Suggestions is one entry of
  `lib/settingsSections.ts`, with Undo for each list in use.
- **Item 9.** `POST /crm/field-rules/suggest` and the proposer are gone. A
  `proposed` row from before still takes an approve, and its line shows no
  confidence number.
- **Fixes of the Batch M reviews, in the same branch.** (1) Each new draft,
  by hand or by the pipeline, builds on the open draft, and the Field map
  card draws the `role`, `target` and `stage` items of a draft. (2)
  `owner_email` joins `fill_rank.NEVER_EMPTY`, so the Owner column stays
  when no Zoho owner is a member. (3) A key whose billed request fails 3
  times in a row parks for 7 days or until its schema hash changes. (4) The
  history names a draft of the pipeline "Suggested by Metorite". (5) The
  preview keeps a Zoho value in a column that a live rule fills.
- **Round 2 of the review (2026-10-17).** (1) A write of a suggestion
  needs the open draft itself, not only its base. An older draft on the same
  base gives 409 `plan_moved`, because its carry dropped the picks of the
  newer draft. The Field map card reads the suggestions again after each
  write, and the panel says in plain words that the map changed. (2) So a
  dismiss of an older draft records nothing. (3) `write_draft` reads the
  dismissals again under the plan lock, with the schema hash of the run, so
  a dismiss during a run does not come back. (4) A NUMERIC rule value
  compares as a `Decimal` (`executor.same_value`). (5) A draft built on an
  open draft of the admin keeps the admin as its author.
- Fences: 12 tests in `test_crm_map_suggest_r8.py` (11 of them R8), 3 in
  `test_crm_field_map_ai.py`, 2 more in `test_crm_map_pipeline_r8.py`, 3 in
  `test_crm_map_pipeline.py`, 3 in `test_crm_executor.py`, 1 in
  `test_crm_fill_rank.py`, 20 in `components/crmQ20.test.ts`, and 4 new or changed in
  `components/fieldMapPlan.test.ts`. One mutation for each key rule made a
  fence fail.

Not in this slice:

- A per-rule approve or reject on the Field map card still moves the
  version in use without carrying the open draft (CRM-Q18-2, "Not in this
  slice").
- The first screen of `/crm` still opens the Deals board, also when a
  module plays Deals.
- Settings → Suggestions has no list of dismissed suggestions.

**Open (owner).** §18.9.6 says that a flip to `shadow` or `on` is the gate
`enforcement-flip`. §18.11.2 made the same flip an owner flip for
`crm.note_labels`, because each request spends the org's credits. The
`crm.map_*` features spend credits too. Until the owner answers, read the
stricter rule: a name in `CRM_DECIDE_ORGS` and a mode other than `off` are
owner flips.

**CRM-Q21 · Promote.** Done when:

1. An approved overlay can move that module's rows from `crm_module_records`
   into the core table, through the executor.
2. It runs one module at a time, under a CRM-Q16 hold.
3. A download comes first. A promote is undone only by a start-over of that
   module.

**CRM-Q22 · Changes and a second source.** Done when:

1. A new field, a new picklist value or a failing rule makes a suggestion
   under the rules of §18.9.4.
2. A record with a new stage value that waits shows in a "Not sorted" lane.
3. A CSV source adapter maps a file through the same plan and pipeline.
4. A HubSpot adapter follows. Its OAuth app is OWNER-GATE.

#### 18.9.7 Verification

- Backend: `uv run pytest tests/unit/test_crm_map_*.py tests/unit/test_crm_fill_rank*.py -q`,
  with the R8 database (`bash scripts/dev_db.sh`), and confirm that no test
  is skipped.
- Registry: `uv run pytest tests/unit/test_email_decide_shadow.py tests/unit/test_feed_decide.py -q`.
  The email and My Day features must behave as before.
- Evals: `uv run python -m evals.crm_mapping --scripted`.
- Frontend: `npx tsc --noEmit && npx vitest run src/app/crm` in
  `workbench/control_plane`.
- Screens: the `visual-review` skill on each changed surface.

### 18.10 Activities on a module record, and a short read that shows (CRM-Q23, CRM-Q24, 2026-10-16)

**Status (2026-10-16).** CRM-Q23a (#1086, migration 275) and CRM-Q23b
(#1098, no migration) are merged. The batch branch `crm-batch-i` holds
CRM-Q24, with no migration, and nobody has merged it yet. CRM-Q23c:
built 2026-10-17 on `crm-batch-m2`, not merged. Verified against code at
`origin/main` `c4bef9ec0`.
Found on DEWiN's import (H-326, H-327).

#### 18.10.1 What the import found

**Activities.** `mapping._activity_links` links a task, a note, a call or a
meeting through `Who_Id` and `What_Id`. A `What_Id` resolves only through
`_MODULE_ENTITY`, which holds Accounts, Contacts, Leads and Deals. An activity
whose parent is any other module finds no target. `_write_record` then counts
it `unlinked` and does not store it. The CHECK `crm_activities_target_required`
(`144_crm.sql`) enforces the same rule.

DEWiN's import read 1,145 tasks and linked none. It read 3,848 notes and
linked 1. DEWiN's notes total 18,674, and other activities add more. They
would be lost the same way, so the `activities` hold stays until CRM-Q23
ships.

**Probe of 2026-10-16 (2 credits).** One page of DEWiN's Zoho Notes showed
`$se_module` set to `Operator_Associates` on all 200 rows. So a note names
its custom module by its API name, as CRM-Q23a assumes. One page of Tasks
showed no `What_Id`, no `Who_Id` and no `$se_module` on all 200 rows. All
200 had one owner and the status "Not Started".

**Owner decision (2026-10-16, in chat).** A Zoho task with no parent record
and no person stays out of Metorite. Metorite never writes to the customer's
Zoho to clean them up. CRM-Q24 shows their count.

**Counts.** Zoho counted 4,947 Payment Made records, and the list returned
3,003. A probe on 2026-10-16 found the cause. The list of v2 and of v8 both
end at the same newest record, and no record waits for approval. Products
gives 9 records to the list and 13 to the count. So the connected Zoho user
cannot see the rest, and Zoho's count ignores that. No code can read a record
that the user cannot see.

#### 18.10.2 Tickets

| Ticket | Slice | Gate | Size | Waits for |
|---|---|---|---|---|
| CRM-Q23a | Link an activity to a module record, and serve it. Backend | AGENT-SAFE | M | — |
| CRM-Q23b | Recover an activity dropped before its module record landed | AGENT-SAFE | M | CRM-Q23a |
| CRM-Q23c 🔨 built 2026-10-17, not merged | The timeline on a module record page. Frontend | AGENT-SAFE | S | CRM-Q23a |
| CRM-Q24 | A short read shows on the Sync health card, with the lost and recovered activities | AGENT-SAFE | M (S until 2026-10-16) | — |

**Not in scope of CRM-Q23.** A composer or any write on a module record. A
push of a module activity to Zoho. A next-activity chip on a module card. The
release of DEWiN's `activities` hold, which stays an admin act. Native mode.

**CRM-Q23a · Activities on a module record, backend.** The spec audit of
2026-10-16 narrowed it. Done when:

1. A migration takes the next free number at build time (275 on
   2026-10-16). It adds `crm_activities.module_record_id`, shown below, and a
   partial index where it is not null. It is expand-only (R6).
   `module_record_id UUID NULL REFERENCES crm_module_records (id) ON DELETE CASCADE`
2. One `DO` block drops `crm_activities_target_required`, adds it again with
   `module_record_id` as `NOT VALID`, and validates it. The block runs only
   when `pg_get_constraintdef` lacks `module_record_id`. A second run changes
   nothing.
3. `_activity_links` adds a module candidate when `$se_module` is not one of
   the four core modules. The engine resolves it in `crm_module_records` by
   module and `ext_id`, in the tenant session. A module that is not mirrored,
   or a record not read yet, stays unlinked. A custom `$se_module` never falls
   back to the core candidates. A module parent gets no `_BUMP_SQL`.
4. Each run counts the dropped activities by `$se_module`, as numbers only,
   under the counts key `activity_drops`. Sync health does not show it as an
   entity row. A test proves that `GET /crm/sync/health` still serves.
5. `GET /crm/modules/{module}/records/{record_id}/timeline` serves the
   activities of a module record. It is read only. An unknown module or
   record gives 404. It keeps tenant isolation. `ActivityModel` gains
   `module_record_id`.
6. Each reader that assumes a core parent still works, and a test covers
   each. The readers are the activity edit and delete routes, the
   next-activity statements, the export and `sync_zoho.push_activities`.

**Built as (2026-10-16).** Migration 275 holds the column, the index and the
CHECK. `mapping._activity_links` gives the candidate `module_record_id` with
the entity `module:<ApiName>`, and `Mapped.parent_module` keeps the name.
`engine._local_id` resolves it only for a module that the profile mirrors.
The drop key is `(none)` when an activity names no module. `activity_drops`
is in `NOT_ENTITY_KEYS` of `routes/crm/sync.py`, so the `failed` sum skips it
too. The route reuses `activities.activity_entries_by` and `merge_page`. The
readers of done-when 6 needed no change. A module-only row never matches
their column. The mirror stamps `zoho_id`, so the push skips the row.
`schema.generated.sql` stays stale on purpose. Fences:
`test_crm_module_activities_r8.py`, `test_crm_migration.py` and
`test_crm_sync_engine.py`.

**CRM-Q23b · Recover a dropped activity.** The spec audit of 2026-10-16
narrowed it. Done when:

1. A dropped activity whose `$se_module` names a mirrored module is kept in
   the cursor state of its entity. The entry is
   `{id: [module, parent_ext_id, first_seen]}`, at most 5,000 for each entity.
   The final-page state, the mid-read state and
   `_KEPT_WHEN_UNAVAILABLE` keep it. A unit test proves each of the three.
2. After `_module_records`, one tenant-session query selects the kept entries
   whose parent now exists. Only those are read again, 100 ids in each call
   (`GET /crm/v2/{Module}?ids=a,b,…`). The step skips a held key
   (`_skip_held`) and stops at `MODULES_RESERVE`. A linked id leaves the list.
   An id older than 7 days leaves it, and a later re-add keeps its first
   `first_seen`. A test proves that 0 recoverable entries make 0 provider calls.
3. An overflow queues one full read through the re-read list. It does so only
   when the first import of the activity entity is done. Every mirrored module
   named in the list must also have `initial_done_at`. It queues at most
   one time in 7 days for each entity. A test proves that a second overflow
   inside 7 days queues nothing.
4. An R8 test proves a new module record and a new note in one run. The note
   links in the same run's recovery step.
5. Take an org with no `zoho:activity_backfill` cursor row, whose profile
   mirrors at least one module. The sync queues one full read of note, call,
   meeting and task. It writes that row in the same transaction. A second run queues
   nothing. An R8 test proves that a hold on `activities` keeps the entry until
   release.

Files: `crm_sources/base.py`, `crm_sources/zoho/client.py`,
`crm_sync/engine.py`, a new `crm_sync/recover.py`, and the tests
`test_crm_activity_recover.py`, `test_crm_activity_recover_r8.py` and
`test_crm_sources_zoho.py`. No migration: the cursor state is `jsonb`.

**Built as (2026-10-16).** The kept list is the key `recover` of the activity
cursor, and `recover_overflow` marks an overflow. `crm_sync/recover.py` holds
the list rules. `engine._recover_activities` runs right after
`_module_records`. `zoho:activity_backfill` holds `queued_at` and
`overflow_at`.

The one full read runs before the activity passes, so on a new org it is the
first import and costs no second read. When an answer by ids lacks an id, the
sync asks for it one more time, and then the id leaves the list. The probe of
2026-10-16 proved the `ids=` read on 3 ids. The cap of 100 comes from Zoho's
documents, and no probe tested it.

Fix round 1 (review of 2026-10-16) stops three loops that spent credits:

- An overflow queues no full read while a module that its list names is
  unavailable. `_mark_unavailable` stamps `initial_done_at` too.
- A refused read by ids pauses that entity for 24 hours
  (`recover_paused_at`). A plain HTTP 401 or an untrusted host fails the run.
- A kept id that a read returns, and that stays on the list, spends one try
  (`recover_tries`). It leaves the list at `RETRY_LIMIT` tries.

A recovery read takes the drop of the same run back out of
`activity_drops`, so the count shows only what the run lost. The step takes
an id that a read by ids cannot send off the list before the call. A source
test fences the `organization_id` predicate of the recovery query. A kept
entry on an unavailable module is still read when its parent row is here.
That read goes to the activity module, not to the refused module, and the
activity then links and leaves.

Fix round 2 (review of fix round 1) closes one more loop. The kept list can
expire in the run that the 7 days of the last overflow read lapse. An empty
list names no module, so the guard let the full read through. Now
`recover_overflow_modules` keeps the modules of the drops that overflowed,
beside `recover_overflow`. The guard checks those modules too. A held module
now holds the guard, as an unavailable module does.

Fix round 3 (review of fix round 2): the guard also waits while a module
that it checks is mid-read. A module that comes back can stop at
`MODULES_RESERVE` before all its records are in.

**CRM-Q23c · The timeline on a module record.** Done when:

1. `ModuleRecordSheet.tsx` shows the timeline of CRM-Q23a, read only.
2. `Timeline.tsx` gets a read-only mode with no composer. `lib/api.ts` and
   `lib/modules.ts` get the fetch.
3. The `visual-review` skill checks the record page in light mode, compact
   density and 375 px.

**Built as** (2026-10-17, branch `crm-batch-m2`, no migration). Each module
record has a Timeline tab. The sheet reads `getModuleTimeline` only while
the tab is on screen. `Timeline` gets `readOnly`: no composer, and a task
shows its state with no control. Fence: `components/crmQ23c.test.ts`.

**Verify CRM-Q23 with:**

- `bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"`
- `uv run pytest tests/unit/test_crm_migration.py tests/unit/test_crm_sync_engine.py tests/unit/test_crm_sync_engine_r8.py tests/unit/test_crm_sync_holds_r8.py tests/unit/test_crm_hidden_module_r8.py tests/unit/test_crm_module_records_r8.py tests/unit/test_crm_modules_routes_r8.py tests/unit/test_crm_next_activity_r8.py tests/unit/test_crm_export.py tests/unit/test_crm_reset_r8.py tests/unit/test_tenant_coverage.py -q`,
  with the new R8 suite. Confirm that no test is skipped.
- `uv run ruff check` on each changed file.
- For CRM-Q23c: `npx tsc --noEmit && npx vitest run src/app/crm` in
  `workbench/control_plane`.

**CRM-Q24 · A short read shows.** Done when:

1. When a full read of a module ends with fewer records than Zoho's count, the
   cursor records `short_by`.
2. The Sync health card shows it: "Zoho counts 4,947. The connected Zoho user
   can read 3,003. Connect with a Zoho admin to read all of them."
3. A read of more than 2,000 records inside one second, with no
   `next_page_token`, raises a named error. It never ends the walk as done.
   A unit test fences it.
4. Sync health shows the activities that have no parent: "1,145 Zoho tasks
   belong to no record. Metorite leaves them out." It reads the `(none)`
   count of `activity_drops`.

**CRM-Q24, made concrete (2026-10-16).** Items 1 to 4 stay. The code check
found three gaps. Each run counts only what THAT run dropped, so an
incremental run after the import counts about 0. No count of the recovered
activities exists. Item 1 names no rule for "fewer". Done when also:

5. `short_by` is a key of the cursor state of each entity and each module,
   with no migration. The sync writes it in the page that ends a full read
   of that entity: Zoho's count minus the mirrored rows of the entity, when
   above 0. Zoho's count is the count that the run read for the entity:
   `_estimate` or `_safe_count` for a core entity, and `_module_estimate`
   for a module. The activity entities get no `short_by`, because
   items 8 to 10 explain their gap.
6. `HealthEntityModel` gains `short_by: int | None`. The line of item 2 shows
   for each row with `short_by`, with the numbers and the label of that row.
7. Item 3 is a named error `ZohoTieTooWide`, a `SourceError` in
   `crm_sources/zoho/client.py`. It applies when the offset read inside one
   second passes 2,000 records and Zoho sends no `next_page_token`. The
   engine counts it as `failed` on the entity, and does not set
   `initial_done_at`.
8. A new cursor row `zoho:activity_drops` keeps, for each activity entity,
   the `activity_drops` of its last full read, by module. The sync writes it
   in the page that ends that full read. So the numbers stay after the next
   incremental run.
9. `engine._recover_activities` counts each kept activity that it links,
   under a new count key `activity_recovered`, by module. The key joins
   `NOT_ENTITY_KEYS`, and a test pins it to a new constant
   `engine.ACTIVITY_RECOVERED_KEY`,
   as a test pins `activity_drops` today.
10. `GET /crm/sync/health` gains one block `activities`, numbers only.
    - `parentless`: the `(none)` count of item 8, by activity entity.
    - `dropped`: the other counts of item 8, by module.
    - `waiting`: the length of the `recover` list of each activity cursor.
    - `recovered_7d`: the sum of `activity_recovered` over the runs that
      started in the last 7 days.
11. The card shows one line for each number above 0, with the label of the
    module. Item 4 is the line of `parentless`. The lines of `waiting`,
    `recovered_7d` and `dropped` say that the notes wait for their record,
    came back, or belong to a module that Metorite does not sync.
12. Tests. A unit test is the fence of item 7. R8 tests in
    `test_crm_sync_health_r8.py` cover items 5, 8, 9 and 10, and show that a
    health read of an org with no cursor rows still serves. `vitest` covers
    the lines of the card.

Files: `crm_sources/zoho/client.py`, `crm_sync/engine.py`,
`routes/crm/sync.py`, `lib/syncHealth.ts`, `components/SyncHealthCard.tsx`,
and the tests `test_crm_sources_zoho.py`, `test_crm_sync_engine.py` and
`test_crm_sync_health_r8.py`. Gate: AGENT-SAFE. Size: M. Waits for: nothing.
CRM-Q23a and CRM-Q23b merged on 2026-10-16. Verify with the CRM-Q23
command, with `test_crm_sources_zoho.py` and `test_crm_sync_health_r8.py`
added to it, and
`npx tsc --noEmit && npx vitest run src/app/crm` in `workbench/control_plane`.

**Built as (2026-10-16).** No migration. `short_by` is in the cursor state
of each core entity and each generic module. A full read is a first import,
a walk, a re-read of a module, a re-read for a field rule or the lead
backfill. The last page of a full read writes `short_by`, and every other
page keeps the old value. A full read with no provider count in its run
keeps the old value too. So the value stays after a re-read for a field
rule in an incremental run.

A read over several runs keeps the mark `full_read` in its cursor. An
activity read also keeps its drops so far under `read_drops`. The row
`zoho:activity_drops` holds `drops` and `at` for each activity entity.

`ZohoTieTooWide` has the code `tie_too_wide`. `engine.TIE_TOO_WIDE_CODE`
names the same code, and a test pins the two, so the engine names no Zoho
class. The client raises the error when the next page of a tie starts at
`OFFSET_LIMIT` (2,000) or later and Zoho sent no page token. The engine
counts `failed` on the entity and keeps the cursor. The next run reads the
same tie again, so the tie costs about 10 credits in each run until a fix
exists.

The tie also STALLS the entity. No record after the tie syncs until Zoho
changes those records, because each run stops at the same page. Fix round
(2026-10-17): the engine sets `tie_too_wide` to 1 in the counts of the
entity (`_Ctx.flag`), and Sync health passes it through in `last_run`. The
card shows "Zoho changed more than 2,000 Deals records in the same second.
Sync of Deals is paused until those records change." Fences:
`test_item_7_a_tie_too_wide_counts_failed_and_never_ends_the_import` and
`crmQ24.test.ts`.

The recovery step counts a kept id that leaves the list after a read by
ids. A resumed import does not carry `activity_recovered`, because the
health read adds the count of each run row. `recovered_7d` also skips the
runs before the last start over.

The card shows a `dropped` line with the words "a module that Metorite does
not sync" only for a module that the sync does not read. Fences:
`test_crm_sources_zoho.py`, `test_crm_sync_engine.py`,
`test_crm_sync_health_r8.py` and `crmQ24.test.ts`.

Fix round (2026-10-17). The first build said that each drop on a synced
module shows under `waiting`. That was false. `engine._note_dropped` keeps
only a drop on a mirrored generic module, so a drop on Deals, Accounts,
Contacts or Leads never reached `waiting`, and the card showed it nowhere.
The overflow of a full wait list (`recover.CAP`, 5,000) showed nowhere too.
The `activities` block now carries `unkept`, by module: each drop on a core
module, and for a mirrored module with the overflow mark, its drops less its
kept entries. The card shows a `dropped` line for each, for example "2 Zoho
activities link to Deals records that are not in Metorite yet." The run
that queues the overflow read clears the mark, and the read sets it again
while the list is still full. So the overflow line can leave the card for
one run. R8: `test_a_drop_on_a_core_module_is_unkept` and
`test_the_overflow_of_a_full_wait_list_is_unkept`.

### 18.11 Insights on the mirrored data (CRM-Q25 to CRM-Q28, 2026-10-16)

**Status (2026-10-17).** CRM-Q25: merged (#1104), no migration. CRM-Q26:
merged (#1100, migration 278), dark. CRM-Q25b, CRM-Q25c and CRM-Q27
(migration 279, dark): built on 2026-10-16 in the batch branch
`crm-batch-i`, with a fix round on 2026-10-17, and merged as #1111
(`d72f92184`). CRM-Q28 (migration 281, dark), CRM-Q29 (two fix rounds,
dark, `CRM_ANSWER_CHECK` is `off`, no migration), CRM-Q30 and CRM-Q30b (no
migration): built on 2026-10-17 in the batch branch `crm-batch-i2`, and
merged as #1116. CRM-Q29 fix round 3: merged as #1120. CRM-Q29 fix round
4 to 7: merged as #1133. CRM-Q29 fix round 8: built on 2026-10-20 on `crm-check-explain`, not merged. CRM-Q28 uses the one number check of
CRM-Q29. Verified against
code at `origin/main` `a8ef53c93`.

**Owner direction (2026-10-16, in chat).** Use the decide, balanced and
powerful tiers to run inference on the CRM data and produce insights. Build
as much as possible the same day.

#### 18.11.1 The rule: numbers come from SQL

A model never adds up records, and it never writes SQL. A number that a
member reads comes from one typed aggregate route. The model chooses a
module, a measure, a field to group by and filters, by name. The route
checks each name against the field definitions of the org, and it binds
each value. Embeddings help the model find text. They never make a number.

| Need | Mechanism | Tier |
|---|---|---|
| Totals, trends, aging and top lists | CRM-Q25, the typed aggregate over every module and field | No model in the query. The chat agent calls it |
| Labels on note text | CRM-Q26, decide questions when a note arrives | Decide |
| Search of note text by meaning | CRM-Q27, embeddings through `kb_index.embed` | Embedding model |
| A weekly digest | CRM-Q28, a scheduled run over CRM-Q25 numbers | Powerful |
| Questions in chat | The CRM agent with its tools (CRM-C7) | Balanced |

#### 18.11.2 Tickets

| Ticket | Slice | Gate | Size | Waits for |
|---|---|---|---|---|
| CRM-Q25 | The typed aggregate over every module and field, and its AI tool | AGENT-SAFE | M | — |
| CRM-Q26 | Labels on notes, on the decide tier, in shadow | AGENT-SAFE | M | CRM-Q23a |
| CRM-Q27 | Search of note text by meaning | AGENT-SAFE | M | CRM-Q26 |
| CRM-Q28 | A weekly digest on the powerful tier | AGENT-SAFE | M | CRM-Q25 |
| CRM-Q25b | One time zone for each month bucket of the aggregate | AGENT-SAFE | S | CRM-Q25 |
| CRM-Q25c | A NUL byte in a list query answers 422 | AGENT-SAFE | S | — |
| CRM-Q25e | Large reads: one read of each record, a split in one statement, a lookup by a Metorite id, a note when one day holds most records, and the long read (tasks 3127, 3128, 3129, 2985 HRD-6) | AGENT-SAFE. Parts 1 to 4 go live at merge. Only part 5, the long read, is dark behind `CRM_LONG_READ_ORGS` | M | CRM-Q25, CRM-Q25c |
| CRM-Q29 | The CRM assistant never misquotes a number | AGENT-SAFE | M | CRM-Q25 |
| CRM-Q30 | A founder question set for CRM insights | AGENT-SAFE | M | CRM-Q25, CRM-Q27 |
| CRM-Q30b | The read tools say when Zoho holds more than the connected user can read | AGENT-SAFE | S | CRM-Q24, CRM-Q30 |
| CRM-Q30c | The read tools say how old the Zoho mirror of a module is (task 3868) | AGENT-SAFE. Dark behind `CRM_MIRROR_AGE_ORGS` | S | CRM-Q30b |

CRM-Q25b, CRM-Q27 and CRM-Q28 have their done-when lists after CRM-Q26
(2026-10-16). To build each ticket is AGENT-SAFE. For CRM-Q26, a mode other than
`off` for `crm.note_labels` is an owner flip, because each request spends the
org's credits (CLAUDE.md §3a rule 3). So is a name in `CRM_DECIDE_ORGS`. The
grant `enforcement-flip` does not cover them. `work_plan.md` §6 registers both.

**Not in scope.** A write to the source. A model that writes SQL. A number
that comes from a model. A per-member record scope (§18.5, CRM-Q12).

**CRM-Q25 · The typed aggregate.** Done when:

1. `GET /crm/aggregate` also takes a generic module (`module:<ApiName>`) as
   the entity. A module that the profile does not mirror gives 404.
2. The measure keeps `count`, `sum_amount` and `weighted`. It can also be
   `sum`, `avg`, `min` or `max` of one field, given as `field=<key>`. A
   field measure takes only a field of type number, decimal, currency or
   percent.
3. `group_by` keeps its fixed keys. A new `group_field=<key>` groups by one
   field, and `bucket=month|quarter|year` sets the bucket of a date. A call
   gives `group_by` or `group_field`, not both. A picklist (the stored type
   `select`), a boolean and a lookup group by value. On a module,
   `group_by=owner` groups by the owner email. A date or a datetime needs a
   `bucket`. The types `multiselect`, `text` and `formula`, and each other
   type, give 422.
   **Changed 2026-10-18:** a call can give neither. The answer is then one
   total over every filtered record, with no group, and `records` holds the
   count of records. A 422 for a field names the valid field keys, at most
   20. Fences: `tests/unit/test_crm_aggregate_r8.py` and
   `tests/unit/test_crm_aggregate_fields_r8.py`.
4. A filter on a module can name a field with one value
   (`field.<key>=<value>`), or a date field with a range (`field.<key>.from`
   and `field.<key>.to`). The core entities keep the list filters they have
   today, and they get no new filter.
5. The route checks each field name against the field definitions of the
   org, or of the module. On a core entity, the field measure and the field group
   read only a custom key that is not a system field and is not retired. A
   name never reaches the SQL text unchecked. Each value is bound. A test
   sends names that try to inject SQL, and each one gives 422. The field SQL
   lives in its own module, `routes/crm/field_sql.py`. `aggregate.py` holds
   no field SQL, and it builds the core filters through `records.list_query`
   only. A fence in `test_crm_aggregate.py` checks both.
6. An answer holds the 50 largest groups at most. `other` holds the measure
   over the rest, and `omitted` holds their count. The order of the answer
   stays as today. The status groups come in board order, the month and date
   buckets in time order, and each other group comes largest first. The
   statement runs under a LOCAL `statement_timeout` of 10 s.
7. The AI tool `crm_aggregate` takes the new arguments, and its entity can
   be `module:<ApiName>`. It shows INR only for a `currency` field and for
   `sum_amount` and `weighted`. `crm_list_fields` and the module record
   tools tell the model the legal names and types. The pinned contract in
   `test_tool_schema_diet.py` changes with the tool.
8. R8 tests cover a sum and a group on a module, a date bucket and a
   filter. They also cover tenant isolation. A sum and a bucket group over
   30,000 seeded module rows each give 200, with no skip, inside the 10 s
   timeout. The test also asserts a tighter bound that the build measures.
   The note "Built as" below records that bound.

Files: `routes/crm/aggregate.py`, `routes/crm/field_sql.py`,
`routes/crm/modules.py`, `routes/crm/fields.py`, the CRM tools module
(`crm_tools.py`), `tests/unit/test_crm_aggregate.py`,
`tests/unit/test_tool_schema_diet.py` and `tests/unit/`.

**Built as (2026-10-16).** `routes/crm/field_sql.py` holds the field SQL.
`aggregate.py` reads it, and `GET /crm/fields/module:<ApiName>` lists the
fields of a module. A statement past the timeout gives 503
`aggregate_timeout`. For `avg`, `min` and `max`, `other` holds that measure
over the folded groups. R8: `tests/unit/test_crm_aggregate_fields_r8.py`.
On the scratch database, one request on a warm engine took 0.10 to 0.18 s
over 30,000 rows, and the test asserts 1 s.

The fix round (2026-10-16) closed four inputs that gave 500. An empty
`group_by`, `group_field`, `field` or `bucket` now counts as absent. A NUL
character in a query name or value gives 422. A number filter takes at most
60 digits and an exponent of at most 100, or it gives 422. A field value
that is no real date, for example `2026-02-30`, counts as NULL. That check
runs on each Postgres version, because `pg_input_is_valid` needs version 16.

**Known difference, fixed by CRM-Q25b (2026-10-16).** On a module, `created_month` and
`updated_month` take the month of the time in UTC. A Zoho time in IST just
after midnight on the first day of a month falls in the month before. The
date buckets of a field use the date that Zoho wrote, so they do not move.

**CRM-Q26 · Labels on notes, in shadow.** Done when:

1. The decide registry (`gateway/decide_features.py`) gains the feature
   `crm.note_labels`, in a new tuple `CRM_FEATURES`. It joins `REGISTERED`
   and `ON_FEATURES`, and it starts `off` for every org. It does not join
   `FEATURES`. That tuple is the email set: two email suites pin it, and the
   email start-up check `configured_on()` reads it.
2. A new setting `crm_decide_orgs` (`CRM_DECIDE_ORGS`) lists the orgs that may
   run a `crm.` feature. It is empty by default. For a `crm.` feature,
   `mode_for` reads it and not `DECIDE_FEATURE_ORGS`. So a change of mode
   never starts every CRM org at once.
3. A migration (next free number at build time) adds the tenant table
   `crm_note_labels`. It has FORCE RLS and an inline foreign key to the org. Its
   `activity_id` is unique, and it references `crm_activities (id)` with ON
   DELETE CASCADE. A row holds the kind, the probability of "needs action",
   the urgency, and the confidence and probabilities of each. It also holds
   `body_md5` of the labeled text, `labeled_at` and `request_id`.
4. The CRM start over deletes the table (`core.RESET_TABLES` and
   `settings._RESET_DELETES`). The generated phases carry it.
5. After a sync run, a background step labels the new or changed notes. It
   runs only for an org whose feature is `shadow` or `on`. It runs outside
   the run lock: after `engine.run_org` in `scheduler._run_one`, and after the
   run that `scheduler.spawn` starts for a request. It binds
   `tenant_session(org)`.
6. A note is new when it has no label row. It has changed when the md5 of its
   subject and body differs from `body_md5`. The step takes the newest first
   (`COALESCE(ext_modified_at, created_at)`). It takes at most 200 notes in one
   step. Each org has a cap of requests for each UTC day, counted before each
   request goes out, so a billed request that fails still counts. The cap is
   1,000 notes over 5 notes a request (`DAILY_NOTES`). While more than 1,000
   notes wait (`BACKLOG_THRESHOLD`), the cap is 5,000 notes
   (`BACKLOG_DAILY_NOTES`, owner decision of 2026-10-16).
6a. A batch that fails for a cause of its own counts one failure for each of
   its notes. Such a cause is an invalid request, an answer that the step
   cannot read, or a timeout. A failed note goes to the back of the queue.
   After 3 failures it waits 7 days, or until its text changes, so one bad
   note cannot block the queue.
7. In `shadow` and in `on`, the step calls `decide_features.ask()`, because
   no old path exists. It names `module_slug="crm"`. It names the
   `connected_by` of the Zoho connection as a proven member, as email names
   the mailbox owner. With no member, the step skips and logs a count. The
   member must still be an active member of this org
   (`my_day_loop.departed`). When not, the step skips, logs a count, and
   spends nothing, because the Console bills the org of the member.
8. One decide request holds up to 5 notes, and 3 questions for each note.
   The first question is a choice of kind: payment, site issue, commercial,
   follow-up, internal or other. The second is a boolean, "needs action". The
   third is a score of urgency with 3 levels. The step clips the subject and
   the body with `clip_fact`, and the body to 2,000 characters. A question
   names its note by its id in `state.notes`.
9. In `shadow` and in `on`, no route returns the labels, and a test proves
   it. A later ticket reads them on the timeline and in CRM-Q25.
10. Each step logs counts and request ids only, never note text. For a `crm.`
    feature, only a 402 starts the cool-down of the registry, and the step
    stops. A 403 starts no cool-down, so it never pauses email `on` for the
    org.
11. `evals/crm_note_labels/` holds synthetic notes with expected labels. It
    passes with `uv run python -m evals.crm_note_labels.run --scripted`.
12. R8 tests cover the table and its RLS, and a step that labels notes
    through a fake decide. They also cover the 200 cap, the daily cap, a
    changed note, the feature `off` path and tenant isolation.

Files: `gateway/decide_features.py`, `acb_common/settings.py`, a new
`gateway/crm_sync/note_labels.py`, `gateway/crm_sync/scheduler.py`,
`routes/crm/core.py`, `routes/crm/settings.py`, the migration and
`infra/postgres/generated/`, `evals/crm_note_labels/` and `tests/unit/`.

**Built as (2026-10-16, branch `crm-q26`, not merged).** Migration 278 adds
the table. `gateway/crm_sync/note_labels.py` holds the step, and
`scheduler.start_labels` starts it. The mode ships `off`, and
`CRM_DECIDE_ORGS` ships empty. A source fence and an R8 read of a company
timeline prove item 9. The model sweep of the eval is not built.

Fix round (2026-10-16). The cap counts requests in Redis, as My Day counts
its calls, under the key of the UTC day, with a life of 26 hours. The
constants are `DAILY_NOTES` 1,000, `BACKLOG_DAILY_NOTES` 5,000 and
`BACKLOG_THRESHOLD` 1,000. With them DEWiN's 18,674 notes take about 4 to 5
days, not 19. A failing batch counts `failures` on its rows, and
`MAX_FAILURES` 3 and `PARK_DAYS` 7 park it. `decide_features.last_no_answer`
names the cause of a failure. The step checks the member with
`my_day_loop.departed`, and a failed read spends nothing.

Round 2 (2026-10-16). A note that failed before goes out in a request of
its own, so only a poison note parks and its batch-mates land. A failure
row clears every label column and the request id, so it never pairs a new
md5 with the label of an older text.

**CRM-Q25b · One time zone for each month bucket (2026-10-16).** CRM-Q25
records a known difference. On a module, `created_month` and `updated_month`
run `date_trunc` on a `timestamptz`, so they take the month in the zone of
the session, UTC. A `datetime` field with `bucket=month` reads the first 10
characters of Zoho's text. That is the date on the clock of Zoho's offset,
+05:30 for DEWiN. So a record made at 00:30 IST on 1 November falls in
October by the first rule and in November by the second.

**The zone (code check of 2026-10-16).** Metorite keeps no time zone for an
org. `org_settings` has no such key, and `user_settings.timezone` is one
member's zone. The Zoho source profile keeps the zone of the Zoho org at
`profile -> 'org' ->> 'time_zone'` (`mapping._org_summary`), for example
`Asia/Kolkata`.

So the CRM zone is that value in the newest profile. A Native
CRM, a profile with no zone, and a name that is not an IANA zone use UTC.
`routes/projects/personal.zone_name` is the one rule of a zone name, and
`aggregate.my_day_rows` already imports it.

Done when:

1. One function, `crm_zone(db, org)`, gives the CRM zone. It lives in
   `routes/crm/field_sql.py`, and each bucket of one answer uses it.
2. `created_month` and `updated_month` of `MODULE_GROUPS`, and the core
   `updated_month`, take the month of `<column> AT TIME ZONE :zone`. The
   zone is a bound value, never SQL text. The core `created_month` stays
   refused in Mirror mode, as today.
3. A `datetime` field bucket reads the whole value as a time with its
   offset, then takes its date `AT TIME ZONE :zone`. A value that is not a
   real time is NULL, as a bad date is today. A `date` field keeps the date
   that Zoho wrote, because a date has no time.
4. A date range filter on a `datetime` field (`field.<key>.from` and
   `field.<key>.to`) uses the rule of item 3. So a filter and a bucket agree.
5. The answer carries `zone`. The tool `crm_aggregate` names it in one line,
   so the chat agent can say which zone it counted in.
6. R8 tests in `test_crm_aggregate_fields_r8.py` prove three cases.
   - A record at `2026-10-31T19:00:00Z` falls in `2026-11` by
     `created_month`, and by `group_field=Created_Time&bucket=month`, for a
     profile that names `Asia/Kolkata`.
   - The same record falls in `2026-10` for an org with no zone.
   - A zone in the profile that is not a real zone gives UTC, not an error.
7. `close_month` and each `date` column do not change.

Files: `routes/crm/aggregate.py`, `routes/crm/field_sql.py`,
`packages/acb_skills/acb_skills/crm_tools.py`,
`tests/unit/test_crm_aggregate.py` and
`tests/unit/test_crm_aggregate_fields_r8.py`. Gate: AGENT-SAFE. Size: S.
Waits for: CRM-Q25, merged as #1104.
Verify with the commands of §18.11.3.

**Built as (2026-10-16).** No migration. `field_sql.crm_zone` reads the zone
of the newest profile through `personal.zone_name`, and a Native CRM gets
UTC. `field_sql.zoned` gives the time of a `timestamptz` on the clock of the
zone. The zone is the bound value `agf_zone`. The month groups of a module
and of a core entity use it.

A `datetime` value must be a full datetime with an offset, or it counts as
NULL. So a value with no offset, or a date alone, now counts as NULL. Before
this slice it gave a month. The range filter of a `datetime` field uses the
same day as the bucket. The tool adds the line "Months count in the CRM time
zone, <zone>." when the answer counts months. R8: six new tests in
`test_crm_aggregate_fields_r8.py`.

Not changed: the filter of one value, `field.<key>=<date>`, on a `datetime`
field still reads the first 10 characters of the value. Item 4 names the
range only.

Fix round (2026-10-17). The rule is now one rule everywhere: a day that a
member picks in the CRM is a day in the CRM zone. Before, the core
`updated_month` read the CRM zone, but `updated_from` and `updated_to` read
UTC. So "the deals updated in October, by month" gave a November group for
DEWiN, and October came out short. `core.extra_filters` now starts and ends
each `created_*` and `updated_*` day at midnight in the CRM zone, through
`field_sql.day_start` and the bound `agf_zone`. The list, the pipeline, the
export and the aggregate all use that one function, so a list and a total
agree. `close_*` reads a `date` column and does not change. R8:
`test_an_updated_range_and_its_months_read_one_clock`.

The same round closed a 500. Python's zone database and the one of
Postgres can differ, so a name that only Python knew made `AT TIME ZONE`
fail. `crm_zone` now also asks `pg_timezone_names`, and a name that Postgres
does not know gives UTC. The process keeps each answer in a cache. R8:
`test_a_zone_that_only_python_knows_gives_utc`.

The tool said "Months count in the CRM time zone" for a `date` bucket too,
and a date takes no zone. The answer now carries `group_field_type`, and the
tool says the line only for `created_month`, `updated_month` and a
`datetime` bucket. Fences: `test_the_tool_names_the_zone_only_for_a_datetime_bucket`
and `test_the_answer_names_the_type_of_the_group_field`.

**CRM-Q25c · A NUL byte in a list query answers 422 (2026-10-16).** The
verifier of the CRM-Q25 fix round found this on `origin/main`.
`GET /crm/deals?q=%00` raises `CharacterNotInRepertoireError` from asyncpg,
and the route answers 500. CRM-Q25 refuses a NUL in the aggregate only.
Done when:

1. Each CRM route that takes a query string answers 422 when a name or a
   value holds a NUL byte. The list, the search, the export and the module
   record routes are in scope. One guard does this, beside the aggregate's
   `_refuse_nul`. It is not a second copy.
2. A test sends `q=%00` and a NUL in a filter value to each route, and gets
   422. A mutation that removes the guard turns the test red.
3. Added 2026-10-16, after a production check on DEWiN at 20:20 UTC. A
   `sum`, `avg`, `min` or `max` of a field that holds no value in any row
   gives `total` null and each group value null, not 0. The answer carries
   `values`, the count of values that the measure read. A `count` stays a
   number. `crm_aggregate` says "no values recorded for <field>" when
   `values` is 0. An R8 test on a field that every row leaves empty, and one
   mutation, prove it.

Files: `routes/crm/records.py`, `routes/crm/aggregate.py` and
`tests/unit/`. Gate: AGENT-SAFE. Size: S. Waits for: nothing.

**Built as (2026-10-16).** No migration. `records.refuse_nul` is the one
guard, and the `_refuse_nul` of `aggregate.py` moved there. `ListParams`
calls it, so the four lists and the aggregate get it. `export.ExportParams`,
the module list and `search_records` call it too. So the slice also changes
`export.py` and `modules.py`, with one call in each. Those routes read their
query string there.

Fix round (2026-10-17). `GET /crm/pipeline` takes `owner`, `source` and
`custom.<key>`, and it had no guard. `pipeline.get_pipeline` now calls
`refuse_nul` before any SQL. The aggregate called the guard a second time,
and `ListParams` already calls it, so that call is gone.

`search_records` is no route. Its 422 makes the command bar leave the CRM
group out, as a database error did before. The fence is
`tests/unit/test_crm_nul_guard_r8.py`. Its first half reads the source, so
it never skips. Verify with `uv run pytest tests/unit/test_crm_nul_guard_r8.py -q`,
with no test skipped.

Item 3 lives in `aggregate.py`. The route adds the count of values of each
group. When the sum is 0, it sets each group value, `total` and `other` to
null. A group with no value beside groups with values still gives 0 for
`sum`, as CRM-Q25 item 2 says. `values` is null for `count`, `sum_amount`
and `weighted`, because they read no field. The fence is
`test_a_field_that_every_row_leaves_empty_has_no_total` in
`test_crm_aggregate_fields_r8.py`.

**CRM-Q25e · Large reads (2026-11-13, tasks 3127, 3128, 3129 and 2985
HRD-6).** The production evidence is from DEWiN, a Zoho Mirror org, on
2026-11-13. The module `Invoices` holds 31,590 records, and `fields` holds
about 3 KB of TOASTed jsonb for each record. A member asked the chat for
sales totals. `crm_aggregate` answered 503 `aggregate_timeout` 24 times and
422 6 times. The run then spent its `AGGREGATE_BUDGET` of 8, and the chat
stopped. Done when:

1. **Each record is read once.** Postgres decompresses the jsonb again for
   each `fields -> key` on the stored row. A total read it up to 17 times a
   row. Every field expression of a module statement now reads the one
   detoasted copy of `field_sql.DETOAST_JOIN`: the measure, the group key,
   the date bucket and each filter. The value read of a text filter
   (`value_counts`) reads each row once too. A core entity keeps its
   `custom` column and its SQL of before, because that column is small.
2. **A split in one statement.** `fields=a,b,c` names 2 to 5 number
   fields. ONE statement gives the total of each. The answer carries
   `split`, one `{field, label, type, total, values}` for each field. Each
   group carries `split`, each field with its value. `field` and `total`
   are those of the first field. A call gives `field` or `fields`, not both.
   A core entity with an overlay refuses a split with 422, and names its
   module.
   The tool takes `fields` as a list, and its text tells the model to ask
   for a split in one call.
3. **A lookup filter by a Metorite id.** The chat finds a record with
   `crm_list_module_records`, and it sends the Metorite id of that record.
   The stored lookup holds the Zoho id, so the filter matched no record.
   Now, when the value has the shape of a uuid, one read by primary key
   finds the `ext_id` of that record. The module of that read comes from
   `lookup_module` of the field definition, and the org from the session.
   The filter then matches that Zoho id too. A Zoho id and a name match as
   before. A uuid of another module or another org matches nothing.
4. **A note when one day holds most records, and a display value.** The
   rule lives in `acb_common/number_sense.py`, which is pure. Other apps
   can use it for their own checks. A bucket concentrates the answer when
   all of these hold:
   - At least 4 OTHER buckets hold records (`CONCENTRATION_MIN_OTHERS`).
   - The bucket holds 20 or more records (`CONCENTRATION_MIN_RECORDS`).
   - It holds 30 % or more of the records (`CONCENTRATION_SHARE`).
   - It holds more than 5 times the median records of the other buckets
     (`CONCENTRATION_RATIO`).
   - A day is not the first or the last day of its month
     (`MONTH_EDGE_IS_NORMAL`), because rent bills on the first day and a
     month, a quarter or a year closes on the last day.

   So 95 rent invoices on 2026-10-01, a year-end batch of 400 of 550 on
   2026-03-31, a year of 3 records beside a year of 60, and last month
   beside the second day of this month give NO finding. DEWiN's 13,222 of
   14,313 October records on 2026-10-17 give one. The check reads the
   20,000 largest buckets at most (`CONCENTRATION_MAX_BUCKETS`), with one
   sort, so 10,000 buckets take less than 50 ms on the event loop.

   The route reads the days of one date field in the SAME scan, as a second
   grouping set, and only when the statement reads the detoasted copy
   already. A plain count, a count by owner and a fixed month read no field,
   so they get no day set and no detoast. The date field is the field of
   the group, else the field of the first date range filter, else `@date`.
   An answer by a date bucket or a month also checks its own groups, and
   its sentence names a bucket ("fall in 2026-10, one month of Invoice
   Date"), never a day. Each finding carries `kind`, `key`, `records`,
   `share`, `value_share` and one `sentence`. The tool puts each finding
   first, as a line that starts with "FIRST".

   The tool also adds a `Display` line to a total of one lakh (or one
   million) and more. That line formats the total in the number system of
   the run, through `acb_common.number_system`. Money is in whole rupees. A
   total in two or more currencies gives one entry for each currency, and
   the line says never to add them. The values of a split, and its "Other"
   line, also follow the number system of the run, and each names its field.
5. **The long read, dark.** For an org on `CRM_LONG_READ_ORGS`, the 503 of
   a total past 10 s carries `long_read: true`. The tool then calls ONCE
   more with `long_read=true`. Its httpx limit is 200 s. The route runs that
   read with ONE deadline of up to 180 s for all its statements. Before each
   heavy statement, the LOCAL `statement_timeout` takes the time left. A
   guard holds one long read for each org, and 2 in the gateway process. A
   second long read waits inside its own budget of 180 s, before it opens a
   session. A wait past the budget, or a wait that leaves less than 30 s
   (`LONG_READ_MIN_SECONDS`), answers 503 `aggregate_busy`. The pool of one
   process is `db_pool_size` 7 and `db_max_overflow` 2, so 9 connections.
   Background work may hold 4 of them. 2 long reads leave 3 connections for
   pages.

   Each call of a CRM read tool has ONE deadline of 260 s
   (`TOOL_CALL_SECONDS`), under the tool limit of 300 s of the orchestrator.
   Every read of the call ends by it. A call takes at most ONE long read,
   only when 200 s or more are left, and never in a headless turn (the
   holder of `acb_llm.attribution.run_ceiling_scope`). A WhatsApp or text
   run takes none too, because its whole-run cap of 240 s (or 420 s) cannot
   hold a read of 180 s and the model calls around it. A long read that runs
   out of time keeps its count of `AGGREGATE_BUDGET`, and its text asks for
   a shorter range, never for the same read again. A 10 s read that ran out
   of time, in a call that took no long read and read nothing, spends no
   count of `AGGREGATE_BUDGET`. Each read still counts against
   `READ_BUDGET`. With the list empty, no 503 offers the long read, and the
   tool calls once and counts as before. `CRM_LONG_READ_ORGS` is an `*_ORGS`
   key, so a SIGHUP reload applies a flip (`docs/flag_reload.md`). A name in
   the list spends nothing, so its flip is gate `enforcement-flip`.

Not in scope: a typed key column or any migration (a later HIGH slice).
The generic "please wait" notice of the chat is another slice of task 2985.

Fences: `tests/unit/test_crm_large_reads.py`, `tests/unit/test_number_sense.py`,
the large-read tests of `tests/unit/test_crm_aggregate_fields_r8.py` (R8),
and `test_every_module_field_reads_the_detoasted_row_once` in
`tests/unit/test_crm_aggregate.py`.

**Built as (2026-11-13).** No migration. Measured on a private scratch
database through the route, the best of three runs. The module held 31,000
records of 3.1 KB each, and 40 % of them on one Invoice_Date.

| Read | Before | After |
|---|---|---|
| A six-month total by month | 1.96 s | 0.65 s |
| A one-month total | 1.26 s | 0.60 s |
| A split of 4 fields | 5.11 s in 4 calls | 0.62 s in 1 call |

The check of one day is in the "After" column. It cost 0.05 s on the
six-month total and 0.14 s on the one-month total. Each total of "After" is
the total of "Before", to the paisa. Each statement that reads a field
joins the detoasted copy once.

**CRM-Q27 · Search of note text by meaning.**

**The facts (code check of 2026-10-16).**

- `gateway/kb_index/embed.py` holds
  `embed(texts, *, org=None, timeout=20.0)`. It returns one vector or
  `None` for each text, in order.
- It posts to the gateway's own `/v1/embeddings` with the model
  `text-embedding-3-small`, at 1,536 dimensions. One request holds 64 texts
  at most, and it clips each text to 8,000 characters.
- It writes no `usage_event` row, so no org pays credits for it
  (`knowledge_base.md` §6.4). Each call writes one log line with the org,
  the count and a token estimate (`chunk.estimate_tokens`, 4 characters for
  each token).
- The vectors of Knowledge live in `kb_chunks` (migration 273), with
  `pgvector` and a partial HNSW index. Its `source_kind` takes only `page`,
  `file` and `document`, and each read must join `kb_pages`
  (`test_kb_visibility_one_seam.py`). So CRM notes need a table of their
  own.

Done when:

1. A migration (next free number at build time) adds the tenant table
   `crm_note_vectors`, in the shape of migration 273. It has FORCE RLS and an
   inline foreign key to the org. It is expand-only, and it passes
   `test_tenant_coverage.py`.
2. Its `activity_id` is unique, and it references `crm_activities (id)` with
   ON DELETE CASCADE. A row holds `body_md5`, `embedding VECTOR(1536) NULL`,
   `embedded_at`, `failures` and `failed_at`. A partial HNSW index covers
   `embedding IS NOT NULL`.
3. The start over deletes the table (`core.RESET_TABLES` and
   `settings._RESET_DELETES`). The generated phases carry it.
4. A new setting `crm_note_search_orgs` (`CRM_NOTE_SEARCH_ORGS`) names the
   orgs, in the grammar of `crm_orgs`. It is empty by default, and
   `routes/crm/flags.py` reads it.
5. A name in `CRM_NOTE_SEARCH_ORGS` is an owner flip. Each request costs
   vendor money that no credit row pays (CLAUDE.md §3a rule 3). The PR adds
   the entry to `work_plan.md` §6, as CRM-Q26 did.
6. After a sync run, a background step embeds the new and changed notes of a
   listed org. The scheduler starts it after the CRM-Q26 step of the org,
   or by itself when that mode is `off`. One step at a time runs for each
   org, outside the run lock.
7. The step binds `tenant_session(org)` for each read and each write. No
   session stays open across an embed call.
8. The rule of CRM-Q26 says which notes are new or changed. A note with no
   row is new. A note whose md5 of subject and body differs from `body_md5`
   has changed. The text is the
   subject and the body, clipped to 2,000 characters (`BODY_CLIP`).
9. The step takes the newest notes first, 640 at most (10 requests of 64).
   The cap counts requests in Redis for each org and UTC day, before each
   request goes out, as CRM-Q26 does. The cap is 80 requests, so 5,120
   notes, in one day. A Redis failure embeds nothing. While more than 1,000
   notes wait, the cap is 400 requests (25,600 notes). A step then takes
   2,560 notes. So the first pass of an org ends in one day (owner request,
   2026-10-17). DEWiN's full pass costs about USD 0.02.
10. The payer check is the one of CRM-Q26 item 7: the `connected_by` member
    of the Zoho connection, still an active member of this org
    (`my_day_loop.departed`). With no such member, the step skips and logs a
    count. The embed door bills nobody today, but the Router will (WS-45
    S5), and then this check names the payer.
11. A `None` vector counts one failure on the row. After 3 failures, the
    note waits 7 days or until its text changes (`MAX_FAILURES` and
    `PARK_DAYS` of CRM-Q26). The step never stores a zero vector.
12. `GET /crm/notes/search?q=&limit=` first checks the org against
    `CRM_NOTE_SEARCH_ORGS`. An org outside the list gets `degraded: true`,
    no hits and no embed call. For a listed org, the route makes the vector
    of the query with no session open, and stops at 0.8 s
    (`QUERY_EMBED_TIMEOUT_S` of `kb_index/query.py`). It then reads the nearest notes by cosine distance
    in a tenant session. `limit` is 20 at most.
13. Each hit holds the activity id, its parent, the time of the note and a
    snippet of 200 characters at most. The parent is the entity and the
    record id, or the module and the module record id. A hit holds no vector
    and no distance. With no vector, the answer is `degraded: true` with no
    hits.
14. The route has the guards of the timeline routes: the CRM switch,
    `feature:crm` and `require_crm_access`. The org comes from the session
    (R5).
15. A new AI tool `crm_search_notes(query, limit=10)` in `crm_tools.py` calls
    the route as the member. It returns note ids and snippets. It tells the
    model that a number must come from `crm_aggregate` (§18.11.1). When the
    answer is `degraded`, the tool says that search by meaning is off or not
    available, and suggests `crm_list_records`.
16. The tool joins `skill_families.py`, `tool_annotations.py` (read only)
    and `addendum.py`. The pinned contract of `test_tool_schema_diet.py`
    changes with it.
17. Each step and each search logs counts, the org and the time only, never
    note text and never a query.
18. R8 tests cover the table and its RLS, and a step with a fake embed door.
    They cover the cap of 640, the daily cap, a changed note and a failed
    vector. They cover an org outside the list, tenant isolation of a search
    and the start over.

**The cost for DEWiN's 18,674 notes.** The clip limits a note to 2,000
characters, about 500 tokens. So the first pass costs at most about 9.3
million tokens. At the vendor's list price for `text-embedding-3-small`,
USD 0.02 for each million tokens, that is at most about USD 0.19.

The builder checks the price at build time. The real notes are shorter, and the
log line of each call gives the estimate. The daily cap makes the first pass
take about 4 days. One search costs one vector of the query, under 100
tokens.

**Open (owner).** D100 item 3 says that the customer pays for AI in credits.
The embed door writes no usage row, so Metorite pays for these vectors, as
it does for Knowledge. Bill CRM vectors in credits now, or wait for WS-45 S5
as Knowledge does? Until the owner answers, the flip of item 5 stays with
the owner.

Files: the migration and `infra/postgres/generated/`,
`acb_common/settings.py`, `routes/crm/flags.py`, a new
`crm_sync/note_vectors.py` and `crm_sync/scheduler.py`. Also a new
`routes/crm/note_search.py` and its router entry, `routes/crm/core.py`,
`routes/crm/settings.py`, `crm_tools.py`, `skill_families.py`,
`tool_annotations.py`, `addendum.py` and `tests/unit/`. Gate: AGENT-SAFE to
build. A name in `CRM_NOTE_SEARCH_ORGS` is OWNER-GATE. Size: M. Waits for:
CRM-Q26 (merged, #1100) and CRM-Q25. CRM-Q25 also edits `crm_tools.py`,
`addendum.py` and `test_tool_schema_diet.py`. Verify with the commands of
§18.11.3, with `tests/unit/test_tool_schema_diet.py`,
`tests/unit/test_tenant_coverage.py` and
`tests/unit/test_kb_visibility_one_seam.py` added.

**Built as (2026-10-16, batch branch `crm-batch-i`, merged as #1111).**
Migration 279 adds `crm_note_vectors`. `crm_sync/note_vectors.py` holds the
step, and `scheduler.start_vectors` starts it. The step waits for the label
step of the run, and it runs alone when the label mode is `off`. Fix round
(2026-10-17): it also waits for a label step that an earlier run started and
that still runs. `start_labels` answers None for that run, and the vector
step started at once beside it. `scheduler._label_tasks` now holds the
running label task of each org. Fence:
`test_the_step_waits_for_a_label_step_of_an_earlier_run`.
`routes/crm/note_search.py` holds the route, and `crm_search_notes` is the
tool. `CRM_NOTE_SEARCH_ORGS` ships empty, so nothing runs for any org.

The build made four choices that the list above does not name.

- A request with no usable vector stops the step with the reason
  `no_vectors`, because the door is down. Fix round (2026-10-17): such a
  request of two or more notes writes NO failure row. Before, a one-day
  outage parked about 1,700 notes for 7 days. A request of one note still
  counts its failure, because it cannot tell an outage from a bad note. So
  a bad note alone in the queue parks, and does not spend a request in each
  run. Fence: `test_an_outage_parks_no_note`.
- Fix round 2 (2026-10-17): a note with no text never goes out. The vendor
  refuses an empty input for the whole request. So one note of whitespace
  in a chunk gave no vector for the chunk, and the outage rule stopped the
  step on the same chunk in each run, for ever. The SQL now leaves out a
  note of ASCII whitespace only, as `note_text` strips it. The step marks
  any other note whose `note_text` is empty with a row that has
  `embedded_at` and no vector. An empty note is no error, so the mark
  counts no failure. The note waits again only when its text changes, and
  the search never finds it. Fence:
  `test_a_note_with_no_text_never_blocks_a_chunk`.
- A failure row clears the old vector, as a CRM-Q26 failure clears the old
  label. So a row never pairs a new md5 with the vector of an older text.
- The tool puts each snippet in the frame of `acb_skills/untrusted.py`,
  because a person wrote the note.
- Fix round (2026-10-17): the addendum names `crm_search_notes` in a
  section of its own, gated on that one tool. The `crm` family section
  renders for an agent that holds any CRM tool, and the orchestrator holds
  12 of 13. Fence: `test_the_orchestrator_is_not_told_about_the_note_search`
  in `test_crm_agent.py`, which renders the orchestrator's real scope.
- A `limit` outside 1 to 20 gives 422, and so does a blank `q`. The query
  goes to the embed door only and never to SQL, so the route needs no NUL
  guard.

A later slice can add a usage row at the call of the door in
`note_vectors._embed`. That call already runs in `job_member_scope` with the
payer of item 10. This build adds no usage row, because the billing
question above is open.

**The cost check.** This session had no web access, so the build did not
read the vendor's price page again. The numbers below use the list price of
record, USD 0.02 for each million tokens. The first pass of DEWiN's 18,674
notes is at most 18,674 × 500 = 9.34 million tokens, so at most USD 0.19.
At 5,120 notes a day, it takes 4 days (3.6 rounded up). One search costs
one vector of the query, under 100 tokens. The log line `knowledge.embed`
of each call gives the real estimate.

R8: `tests/unit/test_crm_note_vectors_r8.py`, with the start over in
`tests/unit/test_crm_reset_r8.py`. Hermetic: `tests/unit/test_crm_note_vectors.py`.

**CRM-Q28 · A weekly digest on the powerful tier.**

**The facts (code check of 2026-10-16).**

- `tier-powerful` is a tier of the Router (`infra/litellm/config.yaml`).
  The gateway calls it through `acb_llm.context.acompletion_with_fallback`.
- A background job names its payer with `acb_common` `job_member_scope`
  (H-152). The member must come from our tables.
- The My Day feed has a gated `crm` provider (`routes/shell/feed.py`).
  Code templates write its why lines, and no model text reaches a card
  (`my_day_feed.md` §4.2).
- The bell of `routes/projects/notifications.py` serves Projects tasks only.
- The gateway has no platform mail sender. The sign-in mail lives in the
  browser tier. The inbox digest (`routes/email/digest.py`) sends from the
  member's own mailbox.
- CRM-Q25 gives numbers through a route and an AI tool, and has no entry
  for a job that has no request.

Done when:

1. A migration (next free number at build time) adds the tenant table
   `crm_digests`, with FORCE RLS. A row holds `week_start`, the numbers as
   `jsonb`, the text, `request_id`, `tries` and `created_at`. `week_start`
   is a date in the CRM zone of CRM-Q25b.
2. A unique index on `(organization_id, week_start)` allows one digest for
   each week. The start over deletes the table.
3. A new setting `crm_digest_orgs` (`CRM_DIGEST_ORGS`) names the orgs. It is
   empty by default. A name in it is an owner flip, because each digest
   spends the org's credits (CLAUDE.md §3a rule 3). The PR adds the entry to
   `work_plan.md` §6.
4. The scheduler starts the digest step of a listed org after a sync run.
   It starts only when the week has no digest yet. The time must also be
   after Monday 06:00 in the CRM zone. The step runs outside the run lock, as the CRM-Q26 step does.
5. The numbers come from a fixed tuple `DIGEST_QUERIES` of 8 CRM-Q25 calls
   at most, written in code. The model never chooses a query. Each call goes
   through one function that the route also calls, with the org bound.
6. A query that fails or passes its timeout leaves its numbers out, and the
   digest says which part is missing.
7. With `crm.note_labels` `on` for the org, the numbers also count the
   notes of the week. They count them by kind and by "needs action". In `shadow`
   they hold no label (CRM-Q26 item 9).
8. One request goes to `tier-powerful`. The prompt holds the numbers as
   JSON, and the rule to use only these numbers and add none. It holds no
   record name, no note text and no email address. `max_tokens` is 1500.
   The request names the job `writing`, so it asks for no thinking
   (`acb_llm.jobs`, task 1128). At 800, the model used the whole cap on 6
   of 6 calls on production. An empty answer logs
   `crm.digest.empty_answer` and counts as `empty`, not as a rejection.
9. One formatter writes each number for the prompt and for the check. The
   code finds each number of the text in the input. A text with a number
   that is not in the input is not stored, and the try counts.
10. The payer is the `connected_by` member, checked with
    `my_day_loop.departed`, and bound with
    `job_member_scope(member, app="crm", agent="crm.digest")`. With no such
    member, the step skips and logs a count.
11. **Cost bound.** One request for each org and week, and 3 tries at most
    in a week (`tries`). The input is 8,000 characters at most, about 2,000
    tokens, and the output is 1500 tokens at most. So an org spends 3
    requests at most, about 10,500 tokens, in one week.
12. A test with a fake model asserts the bound of item 11. The credits of a
    real run are a post-flip check, below, not part of the build.
13. **Delivery, in the app.** `GET /crm/digests?limit=4` serves the newest
    digests, with the guards of the CRM read routes (`require_crm_access`).
    The Reports page (`Reports.tsx`) shows the newest one, with its week, its
    numbers as a table, and a line that says AI wrote the text from them.
14. **Delivery, in My Day.** The gated `crm` provider gains the kind
    `digest_ready`, for one day after a digest is stored. A code template
    writes its why line, and its act opens Reports. It shows no model text.
15. **Delivery by email is not in this ticket.** It sends mail to a real
    person, so it is OWNER-GATE. The gateway has no platform sender, so the
    owner chooses one first. CRM-Q28b holds it, dark behind
    `CRM_DIGEST_EMAIL_ORGS`, empty by default, an owner flip.
16. Each step logs counts, the org, the week and the request id, never the
    text.
17. R8 tests cover the table, its RLS, one digest each week, the Monday
    rule in the CRM zone, the cap of 3 tries and the start over. Unit tests
    with a fake model cover the number check, a prompt with no name and no
    note text, and a payer who left. `vitest` covers the Reports card.

**The queries.** Build with this list. The owner can change it in the PR.

- The open deals by stage.
- The amount by close month, for the next 3 months.
- The new records of each module.
- The deals won and lost.
- The overdue activities.

Files: the migration and `infra/postgres/generated/`,
`acb_common/settings.py`, `routes/crm/flags.py`, a new `crm_sync/digest.py`,
`crm_sync/scheduler.py`, `routes/crm/aggregate.py`, a new
`routes/crm/digests.py`, `routes/crm/core.py`, `routes/crm/settings.py`,
`routes/shell/feed.py`, `routes/shell/feed_rank.py`, `Reports.tsx`,
`lib/reports.ts`, `lib/api.ts` and the tests. Gate: AGENT-SAFE to build. A
name in `CRM_DIGEST_ORGS` is OWNER-GATE. Size: M, and item 14 can split off
as an S. Waits for: CRM-Q25 and CRM-Q25b, and it runs after CRM-Q27. CRM-Q27
also edits `acb_common/settings.py`, `routes/crm/flags.py`,
`crm_sync/scheduler.py`, the two start-over tuples, the generated phases and
`work_plan.md` §6. Item 7 also waits for the owner's flip of
`crm.note_labels` to `on`.

**Post-flip check (OWNER-GATE), not part of the build.** After the owner
names one org in `CRM_DIGEST_ORGS`, the first digest of that org runs. Its
credits come from `usage_event`, because the rate card of production lives
in the Console database. The result goes into this section.

**Built as (2026-10-17, branch `crm-q28-digest`, in the batch branch
`crm-batch-i2`, not merged).** Migration
281 adds `crm_digests`. `crm_sync/digest.py` holds the step, and
`scheduler.start_digest` starts it after each sync run, outside the run
lock. `routes/crm/digests.py` serves `GET /crm/digests`. `CRM_DIGEST_ORGS`
ships empty, so nothing runs for any org.

The build made these choices, which the list above does not name.

- `aggregate.compute` is the one body of `GET /crm/aggregate`. The route
  calls it, and so does each query of the digest, with the org of the run
  bound. A source fence holds the two together.
- `DIGEST_QUERIES` holds 8 calls. They are the open deals by stage, the
  amount of the open deals by stage, and the amount by expected close month
  for this month and the next two. They also hold the deals in a won or lost
  stage that changed in the week, and the new leads, deals, contacts and
  organizations of the week.
- The overdue activities of the list are left out. An activity is no entity
  of CRM-Q25, so no aggregate gives the count, and a number from other SQL
  would break the number rule. The owner can add an entity to CRM-Q25 first.
- In Mirror mode the aggregate refuses the created date (CRM-Q8). So in a Mirror org
  the four "new" parts are always missing, and the digest says so (item 6).
  The owner can change them to "changed in the week" in the PR.
- No query groups by an owner or a record, so the prompt holds no email
  address and no record name. The prompt holds no date of the week either.
  The card and the stored numbers show the week.
- One row holds each week. The step adds one to `tries` in the row in one
  statement before each request, and the statement stops at 3. A CHECK in
  the migration holds the same cap. A refusal for credits (402) gives its
  try back, because no model ran (task 7289). A text that fails the check is not
  stored, and the step writes again while a try is left. A row with no
  `body` is never served.
- The number check is the ONE check of CRM-Q29,
  `acb_common.number_check`. The digest builds no second one. Each number of
  the prompt goes through `format_figure`, so money reads `INR 12,34,567`.
  The sources are the user message of the prompt (`add_text`), and the step
  stores a text only when `check(text, sources).ok`. So the match rule is
  the one of CRM-Q29: a figure matches a source that rounds to it at the
  precision that the text states, and money never matches a percent. The
  check skips a date, a month and a year. It does not read a number written
  as a word, which is its known limit, so the prompt asks for digits.
- The labels of CRM-Q26 count only in `on`. Their SQL is
  `note_labels.week_counts`, beside the one writer of the table, so the
  table keeps one module that names it.
- The My Day card reads the digest only for an org on `CRM_DIGEST_ORGS`, in
  the same session as the other CRM reads (`aggregate.my_day_rows`). Its
  reach class is `none`, so it never leaves My Day. Its link comes from
  `sources.crm_reports_href`, beside the one builder of a CRM link. The new
  kind raises `prefs.MAX_KINDS` from 20 to 21 (`my_day_feed.md` §5.9 item
  10.6).
- A member reads the text, so the system prompt ends with
  `voice_prompt("summary")`, and `test_drafting_voice.py` lists the call.
- Mutations, each run and restored with `git checkout`, and each killed:
  the check passes any figure, the step stores with no check, the try
  statement has no cap, an empty field reads 0, the labels count in
  `shadow`, no payer check, no Monday rule, the route serves a failed try,
  the flag allows each org, one week runs twice, the input is not cut, and
  the route skips `compute`.

**The cost (estimate, not measured on a real model).** A typical digest
of 6 stages, 3 months and the labels is about 4,580 characters of input,
about 1,150 tokens, with the house voice. With a text of about 250 tokens,
one week costs about 1,400 tokens on `tier-powerful`. The bound is 3 requests of at most 2,000
tokens in and 1500 out, so 10,500 tokens for each org and week. The post-flip
check above reads the real credits.

R8: `tests/unit/test_crm_digest_r8.py`, with the start over in
`tests/unit/test_crm_reset_r8.py`. Hermetic: `tests/unit/test_crm_digest.py`.
`vitest`: `src/app/crm/components/crmQ28.test.ts`.

**CRM-Q29 · The CRM assistant never misquotes a number (2026-10-17).**

**Why (owner, 2026-10-16 and 2026-10-17, in chat).** Founders read insights
in the AI chat over their CRM. SQL gives each number (CRM-Q25), but the model
writes the sentence around it. So the model can misquote a number, round it
wrongly, add two results itself or invent one. This ticket puts a check
between the model and the member.

**The facts (code check of 2026-10-17, at `a8ef53c93`).**

- Each agent that holds a CRM tool runs on the native MAF runtime. That
  includes `crm-assistant` and the one assistant, `orchestrator`.
- `orchestrator/_tool_injection._inject_agent_tools` is the one assembly step
  of all three run paths: the stream run, the batch run and the sub-agent.
  WhatsApp uses the batch run. H-236 already puts a per-run view with its own
  middleware there (`_with_egress_guard`).
- A MAF chat middleware wraps each model request inside the tool loop. A
  function middleware wraps each tool call. A context provider adds both to
  one run (`tier_policy.TierPolicyProvider` does this).
- The stream run sends each text delta to the member when it arrives. So a
  check after the stream cannot stop a wrong number.
- CRM-Q28 item 9 needs the same check for the digest.

Done when:

1. One pure module, `acb_common/number_check.py`, finds each number in a text
   and checks it against its sources. CRM-Q28 item 9 imports it, and no second
   number check exists. It has no I/O and no model. It lives in `acb_common`
   because the gateway and `acb_skills` both declare that package.
2. **The rule of a match.** A number in the answer matches when a source holds
   a value that rounds to it at the precision that the answer states. So
   "₹12.3 lakh" matches 12,34,567. The parser reads `INR`, `Rs`, `₹`, `$`,
   lakh, crore, `k`, million, billion, `%` and Indian or Western grouping. A
   scaled number (lakh, crore, `k`, million, billion) states two significant
   digits, or it must be exact. A money value never matches a percent value, and
   a percent never matches money. A number with no unit can match either.
3. **The numbers that are not figures.** The check skips a date, a time, a
   year from 1900 to 2100, a list marker, a number inside a word or an id
   (`Q3`, `H-236`, a UUID), a URL and a code span. An inline list marker
   ("1. Open 2. Won 3. Lost", a run that counts from 1 in order) is no
   figure. A lone "2." is a figure. (Fix round 2.) Only the first marker of
   a run can come after a label, so "Won: 1. Lost: 2." holds two counts.
   "of" and "to" make a year only after a word of time ("the end of 2026")
   or a year ("2025 to 2026"), so "of 2047" and "to 1985" are counts. The
   parser blanks an inline marker first (bold, italic, strike, a citation
   such as `[1]`, `[^1]` or `^1`). So a marker neither hides a count nor adds
   one. "## 2047 contacts" is a count, and a heading number needs its dot.
   (Fix round 3.)
4. **The sources of a turn.** A function middleware records the text of each
   tool result of the run, in memory, for that run only. The arguments of
   each CRM tool call are sources too, and a date in them gives its count of
   days to today. The member's own words of this turn are a source. The
   executor puts them in the run context (`member_message`), and a delegated
   run takes its parent's words. A text that a model wrote is never a source:
   not the packed prompt string, which holds the earlier answers, and not the
   answer of a delegated agent. (Fix round, 2026-10-17.) The ledger adds
   each tool result to its sources when the result arrives, so a check never
   parses the results of the run again. (Fix round 3.) The report of
   `code_task` and the output of a script of the model are no source,
   because a model wrote them (`MODEL_WRITTEN_TOOLS`). A CSV row and compact
   JSON are sources. (Fix round 4.)
5. **The arm.** The check arms when the run records the result of a CRM tool:
   a name in `CRM_TOOL_NAMES`, or one of the four reads of `crm-assistant`. A
   run that reads no CRM tool is not checked and not changed.
6. **The check.** On an armed run, the chat middleware holds each model
   response until it ends. Then it checks the text against the sources. When
   a response passes, it goes out with no change. So the normal path makes no extra
   model request, and its cost is one parse of the text.
7. **A mismatch: the chosen behaviour.** The first failed answer of a run gets
   ONE more model request. That request names each number that matched no
   source, and it says how to fix it. The check reads the second answer too.
   When the second answer also fails, or when the run has used its one retry,
   the member gets a fallback. The fallback says that a number did not match,
   and it then shows the figures of the CRM tools as they came. The member
   never sees the failed draft. The check removes the text of a failed step
   that also calls a tool, and it keeps the tool call. A display call (a card
   of `emit_generative_ui`, `make_report`, `make_document`, or a text file of
   `write_artifact`) shows its arguments to the member. So the check reads
   the shown text of its arguments too. A failed card fails the whole
   answer, as a failed text does, and the card never ships. (Fix round.)
   *(Changed in fix round 7, owner direction: give the number with a
   caveat, never lose the answer.)* The one retry stays. When the retried
   answer still fails, or when the run has used its retry, the answer goes
   out with its cards. The server then adds one short note: "I could not
   check these figures against the CRM data: <figures>. Please verify them
   before you rely on them." The note names 5 figures at most, in plain
   words. The fallback stays only for an answer with no text. `shadow` does
   not change.
   A WhatsApp element (`whatsapp_ui`) is a display call too. The check
   removes the text of a failed step only when the step shows the member
   nothing. A failed step that calls a display tool or `share_artifact`
   fails, and gets the retry or the fallback. (Fix round 3.) The text of a
   failed step goes out only when each call is a CRM read or a memory read
   (`QUIET_TOOLS`). Each other call fails the step. The question and
   confirmation cards are display calls. (Fix round 4.)
8. **A derived figure** *(changed in fix round 2, 2026-10-17, from the 31
   founder questions of CRM-Q30)*. A founder asks for a figure that two tool
   results give, for example net cash flow, received minus paid (Q21). So a
   figure also matches when it equals, at its stated precision, the sum or
   the difference of two tool figures of one kind (money with money, plain
   with plain). A percent figure also matches the percent change or the
   percent share of two tool figures. Only pairs count, never a chain of
   three. Only figures of the tool results of this run take part, not the
   member's words and not the tool arguments. Money never matches a percent,
   except through the two percent rules. A number that no pair gives still
   fails, also when it is near a pair result. The CRM section of
   `addendum.py` and the instructions of `crm-assistant` say this, and say
   that anything more comes from another `crm_aggregate` call. The model
   writes each figure in digits. *(Changed in fix round 3.)* A derived
   figure passes only when the same answer also states BOTH operands, each
   as a figure of its own. A derived figure gets the room of its stated
   precision and no more. "About" gives room only to a figure that a source
   holds. So Q21 of CRM-Q30 states received and paid out with the net.
   *(Changed in fix round 4.)* The two operands come from the citing
   figures next to the derived figure in its sentence: the nearest two
   before it and the nearest one after it. A word of derivation must stand
   near it. Two cited percents give a sum or a difference. *(Changed in fix
   round 5.)* The window is the block, up to a blank line, with two citing
   figures on each side. A percent in brackets or a table cell right after
   a figure is its share, the whole of a stated share derives, and so does
   an average.
9. **The seam.** `_inject_agent_tools` puts the check provider on the per-run
   view of each native MAF agent that holds a CRM tool, after the H-236 step.
   That covers the stream run, the batch run and the sub-agent. No second
   runtime and no second middleware chain exist. A Copilot SDK agent gets no
   check. Today no Copilot agent holds a CRM tool.
10. **Streaming.** On an armed run, the text of a model response reaches the
    member in one piece when the response ends, not token by token. A run that
    is not armed streams as before. The thinking text and the tool calls of a
    held response go out in their order, with the text. While it holds, the
    check puts a sign of life (`answer_check.held`) on the run queue at most
    each 15 s, and only when the model sent an update. The executor resets
    its idle watchdog on it and shows nothing. A model that stops sending
    still meets the watchdog. (Fix round.)
11. **The flag.** `CRM_ANSWER_CHECK` is `off`, `shadow` or `on`, and the
    default is `off`. `shadow` checks each armed response at its end and logs
    the count of mismatches, with no hold and no retry. `on` does items 6 and
    7. A value on a box is the grant `enforcement-flip`. The one reader is
    `acb_common.settings.crm_answer_check_mode`, so the orchestrator reads
    the mode before it imports the check. (Fix round.)
12. **The cost bound.** A passed check makes no model request. A run makes one
    extra model request at most, whatever fails.
13. **Logs.** Each check logs `answer_check.checked` with the run id, the
    count of numbers, the count of mismatches and the outcome. It never logs a
    number or a text.
14. **Tests with a scripted fake model.** A correct answer passes with no
    extra request. A misquoted number is caught, and the second answer goes
    out. An invented total is caught. Two failures give the fallback. INR,
    lakh, crore and percent forms parse. A run with no CRM tool holds nothing.
    A fence pins the one seam and the one number check.

Files: `packages/acb_common/acb_common/number_check.py` (new),
`packages/acb_skills/acb_skills/answer_check.py` (new),
`acb_common/settings.py`, `orchestrator/_tool_injection.py`,
`acb_skills/addendum.py`, `apps/agents/agent-crm/instructions.md`,
`tests/unit/test_number_check.py` (new),
`tests/unit/test_crm_answer_check.py` (new) and the DOX files. Gate:
AGENT-SAFE to build. `shadow` or `on` on a box is `enforcement-flip`. Size: M.
Waits for: CRM-Q25, merged as #1104. No migration. CRM-Q28 item 9 imports
item 1, so CRM-Q28 merges after this ticket, or it rebases onto it.

Verify: `uv run pytest tests/unit/test_number_check.py tests/unit/test_number_check_invented.py tests/unit/test_crm_answer_check.py tests/unit/test_crm_agent.py tests/unit/test_tool_schema_diet.py tests/unit/test_generated_addendum.py -q`,
and `uv run python scripts/affected_tests.py --base origin/main`.

**Built as (2026-10-17).** Branch `crm-answer-check`, with two fix rounds,
merged in Batch I2 (#1116). Fix round 3 is merged as #1120. Fix rounds 4
to 7 are merged as #1133. Fix round 8 is built on 2026-10-20 on the branch
`crm-check-explain`, not merged. No migration. The owner set
`CRM_ANSWER_CHECK` to `shadow` on production on 2026-10-20, until round 8
ships and its replay shows under 1 in 20.

- **The shared API, for CRM-Q28 item 9.** `acb_common.number_check` gives
  `find_figures(text) -> list[Figure]`, `Sources()` with `add_text(text)` and
  `add_value(value, kind)`, `check(text, sources) -> CheckResult` and
  `format_figure(value, kind, decimals=0)`. `sources` is a `Sources` or a list
  of texts. `CheckResult.ok` is true when each figure matched, and
  `CheckResult.unmatched` holds each `Figure` that failed. A `Figure` holds
  `text`, `value`, `kind`, `unit` and `exact`. The kinds are `PLAIN`, `MONEY`
  and `PERCENT`. So the digest writes each number of its prompt with
  `format_figure`, reads the prompt into `Sources`, and stores a text only
  when `check(text, sources).ok` is true.
- **The chat half.** `acb_skills/answer_check.py` holds the ledger of a run,
  the two middlewares and `AnswerCheckProvider`.
  `_tool_injection._apply_answer_check` is the one seam.
- **The two prompts.** The CRM section of `addendum.py` and
  `agent-crm/instructions.md` say that a new total comes from another
  `crm_aggregate` call, and that the model writes each figure in digits.
- **What the tests measure.** With a scripted model in a real MAF `Agent`, on
  the stream run and the batch run: a true answer makes 2 requests, a
  misquote 3, and two failures 3, with the fallback. A later failure in the
  same run makes no second retry. A bad card with clean text makes 4
  requests, and only the good card is drawn. A bad card with bad text gives
  the fallback and no card. Through the real executor
  (`test_crm_answer_check_executor.py`), the packed prompt of production is
  no source, and a held answer that streams for 1.6 s outlives an idle bound
  of 0.6 s.
- **The fix round (2026-10-17, the review of Batch I2).** Six findings. The
  packed prompt was a source (P1). A card was not checked (P1). The hold
  could meet the idle watchdog (P2). True answers failed on a value of a
  tool argument, a phone number or an approximation (P2). A plain count from
  1900 to 2100 and a multiplier (`5x`) were not checked. A box with no
  `acb_skills` raised while the flag was off. Each one has a fence and a
  mutation.
- **The rules of the number check, after the fix round.** A plain
  four-digit number from 1900 to 2100 is a year only after a word such as
  "in", "since", "FY" or a month, or at the start of a range ("2025-26").
  Else it is a count, and the check reads it. `5x` is the figure 5. A phone
  number is no figure (`+91 98450 12345`, `98450 12345`, `(080) 2345-6789`,
  and ten digits from 6 to 9 with no grouping). After "about", "around",
  "roughly", "nearly", "almost", "close to", "some", `~`, `≈` or the other
  words of `_APPROX_BEFORE`, a number matches a source within 10 percent of
  it.
- **Fix round 2 (2026-10-17, the verifier of Batch I2).** It ran the 31
  founder questions of CRM-Q30 through the check, and 9 true answers
  failed. Four changes: the derived figures of item 8, the inline list
  markers of item 3, a behaviour test of the seam through
  `_inject_agent_tools`, and an entry for `CRM_ANSWER_CHECK` in `work_plan.md`
  §6.1.
- **Fix round 3 (2026-10-17, the review of round 2).** The review said
  "APPROVE for a dark merge and for `shadow`, REQUEST-CHANGES before `on`".
  It measured that 92 to 100 percent of invented numbers passed the pair
  rule. Seven changes, each with a fence and a mutation:
  1. A derived figure needs both operands in the answer, each as a figure
     of its own, and it gets no room for "about" (item 8). Fence:
     `TestDerivedFigures` in `test_number_check.py`.
  2. `whatsapp_ui` is a display tool. `share_artifact` shows a file, so a
     failed step that calls it fails. A strip passes only a step that shows
     the member nothing (item 7). Fence: `test_crm_answer_check.py`.
  3. The Tier 1.5 and Tier 2 relays drop the hold beat
     (`executor._relayable`). A delegated native run puts its beat on the
     queue of its parent, so before this a Copilot or Tier 2 parent sent it
     to the member. Fence: `test_each_relay_of_a_run_queue_drops_the_hold_beat`
     in `test_crm_answer_check_executor.py`, which reads each relay of a run
     queue in `executor.py` (8 sites).
  4. The ledger builds its sources as each result arrives (item 4). One text
     adds 200 figures of a kind at most to a derive pool
     (`MAX_DERIVE_PER_TEXT`). A full pool of 500 drops its OLDEST value, so
     the newest results always take part. The fallback keeps the 3 newest
     results of `FALLBACK_TOOLS` only. Fence: `TestFixRound3Sources` and the
     ledger tests.
  5. The parse rules of item 3: "of" and "to" before a count, the inline
     markers, a count after a label, and a heading. A scale letter stays on
     the line of its number, so "12,10,000" and a next line "B: …" is no
     billion. Fence: `TestFixRound3Parse`.
  6. `_CODE_LIKE` reads the shape of code, not a word. "An expected return of
     ₹5 lakh" is prose, and the check reads its number. Fence:
     `test_prose_with_a_code_word_is_still_checked`.
  7. Q21 of CRM-Q30 asks for what came in and what went out, and its answer
     states both operands of the net. Fence: `test_crm_founder_questions.py`.
- **Fix round 4 (2026-10-17, the adversarial review of round 3).** The
  review said "shadow yes, on no". Nine changes, each with a fence:
  1. A failed step goes out without its text only when EACH call is in
     `QUIET_TOOLS`: the CRM reads (`ARM_TOOLS`) and the memory reads
     (`RECALL_TOOLS`). Any other call fails the step, so an unknown tool
     fails closed. `ask_questions` and `request_confirmation` are display
     tools, so the check reads the numbers of their cards. Fence:
     `test_crm_answer_check.py`.
  2. After a currency sign, `m`, `mm` and `b` are a scale ("₹19.2m",
     "$4.5b"). A no-break space can come before a scale word. A currency
     sign before digits glued to letters ("₹19.2xy") gives a figure that
     always fails, so a figure after a currency sign never disappears.
     Fence: `TestFixRound4Scale`.
  3. **The choice for code.** A text that a model wrote, or that a script of
     the model printed, is NO source. `MODEL_WRITTEN_TOOLS` holds the
     delegations, `code_task`, `run_script`, `run_command` and
     `code_task_run_command`. A number that only such a result holds fails,
     and the model gets the figure again from a CRM tool. Fence:
     `test_text_that_a_model_wrote_is_no_source`.
  4. A derived figure takes its operands only from the citing figures next
     to it in its sentence: the nearest two before it and the nearest one
     after it. A word of derivation ("total", "net", "minus", "gap",
     "difference", "change", "share", "of", "more than", "less than", "so"
     and the other words of `_DERIVE_WORDS`) must stand near it. Fences:
     `TestFixRound4Derivation` and the k corpus of
     `test_number_check_invented.py`.
  5. Two cited percents give a gap: "45% and 35.2%, a gap of 9.8 points". A
     percent pool gives only a sum or a difference, never a share. Fence:
     `test_a_gap_of_two_percents_passes`.
  6. The win-loss and owners reports of `crm_report` say "The window is the
     last 90 days.", so "in the last 90 days" has a source. Fence:
     `test_the_win_loss_report_says_its_window`.
  7. "About" gives a percent 1 point at most (`APPROX_PERCENT_POINTS`), so
     "nearly 66%" fails against 60%. Fence: `TestFixRound4Approx`.
  8. A CSV row ("region,1234567,88") and compact JSON
     (`{"target":1234567}`) are sources. A CSV row holds only numbers,
     dates and fields with no digit, so a grouped number in prose gives no
     parts. A new value waits in a list, and the book sorts once, not on
     each insert. The ledger reads a result over 20,000 characters on a
     worker thread, and sorts the book there. Fences: `TestFixRound4Sources`
     and `test_a_large_result_is_read_off_the_event_loop`.
  9. "4:1", "17/29", "7th" and "#9" are known limits (below). "3x" is the
     figure 3. Fence: `TestFixRound4Limits`.
- **The measured rate (fix round 3).** `test_number_check_invented.py` builds
  70 answers with a seeded generator. Each of them holds two true figures
  of the tool results and one invented figure in seven forms: whole lakh, lakh with one
  decimal, "about" lakh, crore, whole percent, percent with one decimal and
  a count. An oracle in the test makes sure that the invented figure is no
  tool figure and no sum, difference or percent of the two stated figures.
  With a money result of 12 groups, 25 of 70 passed on `413ebb1c8` (36
  percent), and 0 of 70 pass after round 3. With 50 groups, 52 of 70 passed
  (74 percent), and 0 of 70 pass now. The fence holds the rate under 10
  percent.
- **The measured rate (fix round 4).** The review found a fault in the
  generator: a form with one decimal could print "₹10 lakh" for 10.0. Round
  4 prints each such form with its decimal. A second corpus cites k true
  figures in one sentence, in the shape of the review's probe: 200 answers
  for each k. With the rule of round 3, 7.0 percent passed at k = 4, 9.0
  percent at k = 6 and 14.0 percent at k = 10. With the rule of round 4, 0
  of 200 pass at each k. The fence holds the rate under 5 percent at each k.
- **Fix round 5 (2026-10-18, the final review of round 4).** The review said
  NOT-ON-READY. Round 4 failed 7 of 25 true founder answers and 6 of 7
  breakdown shapes, and a question card failed on "Last 90 days". Changes:
  1. **The window of a derived figure is its block**, up to a blank line. A
     paragraph, a list and a markdown table are each one block. Two citing
     figures on EACH side of the figure give its operands. A percent in
     brackets or in a table cell right after a figure is the share of that
     figure in a figure of the block, with no derive word ("₹7.06 crore
     (52%)", "| ₹13.53 crore | 100% |"). The whole of a stated share
     derives ("12 of 20 closed deals, a 60% win rate"), and so does a money
     figure over a count near "average", "per", "each" or "over". "more",
     "less", "higher", "lower", "between" and "that is" are derive words.
     Fences: `TestFixRound5TrueShapes`, with 13 true shapes and 6 of the same
     shapes with a wrong figure, and the k corpus of round 4.
  2. **A choice is no claim.** In an option of `ask_questions`, a figure
     right after a choice word ("top", "last", "next", "first", "above",
     "below", "over", "under", "at least", "at most", "more than", "less
     than", "within", "up to") is skipped. "Proposal (Rs 5.9 crore)" is still
     checked, and so is the question text. Fences:
     `test_a_choice_in_an_option_label_is_not_checked` and
     `test_a_claim_in_a_question_card_is_still_checked`.
  3. **The retry note states the rule**: state BOTH tool numbers in the same
     paragraph, next to the result, with a word of derivation. Fence:
     `test_the_retry_note_states_the_rule_of_the_check`.
  4. Cheap fixes, all done: both ends of a range are read with the shared
     unit ("₹3-25 lakh", "5-17 deals"). A scale word on the next line joins
     ("₹14" and a new line "crore"), and a scale letter still does not. A
     percent never quotes a plain count ("down 12%" against a count of 12).
     A JSON or CSV value can still stand for a percent. Fence:
     `TestFixRound5Parse`.
- **The measured rate (fix round 5).** The review's 25 true founder answers:
  7 failed with round 4, 0 fail now. Its 7 breakdown shapes: 6 failed, 0
  fail now. Its 40 invented figures: 7 passed with round 4, 4 pass now (a
  sign that is not compared, numbers in words, a CSV table in an answer,
  and "₹14 crore" that rounds to the true ₹13.53 crore). The k corpus stays
  at 0 of 200 at k = 4, 6 and 10. The review's probe4 at k = 10: 1 percent
  for all forms, 2 percent for a whole percent and 4 percent for a crore
  with one decimal, as in round 4.
- **Fix round 6 (2026-10-18, the review of round 5, NOT-READY).**
  1. **A total with its parts is a sum**, with no derive word. The parts
     stand in brackets or after a colon right after the total ("27 (20 won,
     7 lost)", "27 deals: 20 won and 7 lost", "25 deals (12 + 8 + 5)"), or
     before it with a colon, "=", "make" or "together" ("Won (20) and Lost
     (7): 27"). Each part must cite a tool figure, never the member's words.
     Two to 8 parts add up to the total at its stated precision, so "28 (20
     won, 7 lost)" fails. Fence: `TestFixRound6Parts`.
  2. **A ratio of two cited figures** ("₹13.53 crore is 6x ₹2.245 crore",
     "6 times") derives, with the two figures next to it in its block.
     Fence: `TestFixRound6Ratio`. A rank, a limit, a rate and a share of a
     whole that the answer does not state stay unchecked by any rule. The
     retry note now tells the model to state the whole, or to cite the
     figure as the tool gave it.
  3. **A failed check never loses the turn.** In `on` mode a check that
     raises logs `answer_check.check_failed` and sends the answer unchanged.
     A spec nested too deep gives its raw text or nothing, and never raises.
     Fences: `test_a_check_that_raises_lets_the_answer_through` and the
     deep spec tests.
  4. **Both numbers of a fraction are read.** "Won 25/40" fails. The second
     number passes when it is the first plus ANOTHER source value, so "Won
     20/27" passes (20 won and 7 lost) and "Won 20/40" fails. A month or a
     year ("07/2026", "2025/26") is no fraction. Fence:
     `TestFixRound6Fraction`.
  5. **The book takes its lock** to add, sort, match and cite. Fence:
     `test_a_match_takes_the_lock_of_the_book`.
- **The measured rate (fix round 6).** The review's true answers (p1, p6
  and p8, 95 answers): 32 failed at the first try with round 5, and 23 fail
  now. Each of the 23 states a figure that no tool gave and that no
  figure of the answer gives: a share or a rate of a whole that the answer
  does not state, a rank, a limit, a window that the member asked for, a
  ratio with no figures, or a sum with no derive word or parts shape. The
  review's invented figures: 3 of 20 pass (each states a true tool figure
  in a false context), and "Won 25/40" now fails. Probes 1 to 11 are as in
  round 5.
- **Fix round 7 (2026-10-19, the review of round 6, NOT-READY).**
  1. A day and a month ("15/11", "3/11") and a set phrase ("24/7",
     "50/50") are no fraction. "Won 25/40" still fails, and "Won 20/27"
     still passes. Fence: `TestFixRound7Fractions`.
  2. A total is the sum of EVERY listed part of its kind, not of any first
     two. "₹2.4 crore (₹1.84 crore, ₹0.59 crore, ₹7.06 crore)" and "Open: 20
     (12, 8, 5)" fail. Fence: `TestFixRound7Parts`.
  3. The whole of a fraction passes only when it is a source figure, or
     when its first number and the rest are two counts of ONE line of a
     tool result ("won 20, lost 7" makes 27). So "Won 20/23" fails beside
     "Closed with no date: 3".
  4. Counts and money in one bracket each add up on their own: "Open: 25
     deals, ₹9.49 crore (Qualification 12 · ₹1.84 Cr, …)". A ratio ("5x")
     is never a quote of a count 5.
  5. The answer is never replaced (item 7 above). Fences:
     `test_two_failures_deliver_the_answer_with_a_caveat`,
     `test_the_caveat_names_at_most_five_figures_in_plain_words` and
     `test_an_answer_with_no_text_still_gets_the_fallback`.
- **The measured rate (fix round 7).** The review's true answers (p1, p6,
  p8 and the 13 of p9, 108 answers): 29 failed at the first try with
  round 6, and 24 fail now. Of the 13 true answers of p9, 1 fails, and its
  parts add up to ₹9.49 crore, not to the ₹13.53 crore that it states. With
  round 7 none of these answers is lost: a failed one goes out with the
  caveat. Invented figures of p5, p8 and p9 (39): 13 passed with round 6,
  10 pass now. Each of the 10 is true arithmetic of true tool figures under
  a false label, a day and a month, or a ratio that rounds.
- **Fix round 8 (2026-10-20, owner, after a true answer in production got a
  confusing note).** A web answer about one module added three sums, took
  one from another, and showed a table in lakh with no unit. The note named
  "₹10.62 crore, ₹32.92 crore, ₹22.30 crore, 959.8, 592.6 and 41 more".
  `tests/unit/test_crm_answer_check_explain.py` rebuilds the run, and the
  check of round 7 fails the same figures in the same order. Four causes,
  each with a fence:
  1. **A derived figure was no operand.** "₹32.92 crore" passed as a sum of
     three tool figures. So "the other ₹10.62 crore (₹32.92 crore less
     ₹22.30 crore)" failed, and each figure that stated a sum again failed
     too. Now a derived figure of three significant digits or more is an
     operand of the next pass (three passes at most), and a figure that
     states it again passes. "other" is a derive word. A money figure takes
     the plain pool too, because a module total has no currency sign.
  2. **A table cell had no unit.** A bare number of a markdown table takes
     the unit of its column: from its header cell ("Amount (₹ lakh)"), from
     the line above the table ("in crore"), or from the scale, lakh or
     crore, at which the column matches the tool values and not as it
     stands. The whole column takes one scale. A column of row totals takes
     the scale of the other columns. A count column keeps its counts.
  3. **A row total had no rule.** A cell that is the sum of the other cells
     of its row with the same unit derives, and so does a cell of a "Total"
     row that adds up its column.
  4. **A count of groups had no source.** The count of the lines of a list
     of three lines or more, and that count less its empty groups, are
     sources. So "the 11 tagged regions" passes beside 12 groups with one
     "(none)".
  5. **The note.** It never lists raw figures alone (`note_text`). A failed
     figure that is the sum or the difference of two figures of the answer
     gets one sentence: "₹4.80 crore is ₹13.99 crore less ₹9.19 crore."
     More than 3 failed figures, or 2 or more that are over 30 percent of
     the figures, are a limit of the check. The note then names no figure,
     and adds "How I got these numbers": one line for each CRM read, from
     the head line that the server wrote, with its filters. An empty group
     that holds a tenth of its total or more, and whose value the answer
     states in the sentence or the table row of a failed figure, gives ONE
     question: "In Deals, 69% of the sum of Amount has no
     Region. Should I show those records as their own group, "No Region",
     or group them by another field?" An open CRM question of the run gives
     a line that points to it. One to three failed figures each get a
     reason and an action: "I could not find ₹4.10 lakh in the CRM results.
     It may be my own calculation. Ask me how I got it, or check it in the
     CRM." A figure within 10 percent of a CRM figure names it as the
     nearest, and a percent asks which figures it compares.
  6. **The log** names the kind of the note (`note=none`, `explained`,
     `named`, `how` or `question`), in `shadow` too. It never holds a figure
     or a text. `scripts/crm_answer_check_replay.py` counts the kinds of the
     journal and replays stored answers offline.
- **The measured rate (fix round 8).** The rebuilt run: 61 figures, 46
  failed with round 7, 0 fail now, in four forms of the unit. Probes p1 to
  p11 of the round 5 review give the same output before and after, so no
  invented figure passes that failed before. The journal of the gateway
  for the 7 days to 2026-10-20 holds 15 armed runs. With the counts of
  round 7 alone, 5 final answers fail (33 percent), 4 with a named note
  and 1 with "How I got these numbers". That is an upper bound, because a
  count cannot show what round 8 passes. The rebuild of one of the 5 now
  gets no note. A replay of the stored answers needs the chat
  rows of the runs, which only an operator reads. Until that replay shows
  under 1 in 20, `CRM_ANSWER_CHECK` stays `shadow`.
- **Not done in round 8.** The question of an empty group is text in the
  note. It does not go through the CRM-Q32 store, the card on the web or
  `text_asks` on WhatsApp yet, because no question kind holds a group field
  with no value, and the spec records no decision of what its answer
  changes.
- **Mutations.** 13 mutations in the build, 12 more in fix round 1, 9 in
  fix round 2, 21 in fix round 3, 21 in fix round 4, 15 in fix round 5,
  11 in fix round 6 and 9 in fix round 7, one or more for each fix. The suites
  kill each one. The rules: the room for rounding, money against a percent, a
  date, an exact scaled number, the arm, the model's text as a source, no
  extra request on a pass, one retry for each run, no draft in the fallback,
  no text on a failed tool step, the seam, the default mode, and no note text
  in the fallback.
- **The grant.** The retry is one more request of the member's own chat turn.
  The member's chat pays for it as for each other request, so no new payer
  exists. That is why `enforcement-flip` covers a value on a box. The owner
  can make it an owner flip in the PR.
- **Known limits.** A number in words ("seven deals") is not checked, so the
  prompts ask for digits. The sign of a number is not compared. A Copilot SDK
  agent gets no check. When a parent agent quotes the answer of a delegated
  `crm-assistant`, the parent's own run checks nothing, because it read no
  CRM tool itself. The delegated run checks its own answer. A figure of an
  earlier turn is no source, so the model must read it again with a tool,
  or the check fails it. A card of React code shows nothing that the check
  can read, so its numbers are not checked. A card's number under a layout
  key (`width`, `size`, `level` and others) is not checked. An approximation
  word gives a room of 10 percent, so "about ₹5 lakh" passes against
  4,60,000. On a percent the room is 1 point at most. A made-up number can
  still pass when it is equal by chance to a sum, a difference or a percent
  of two figures next to it in its block. A true derived figure fails when
  its operands stand in another block or with no word of derivation, and
  the model then writes it again. A table or a CSV in an answer with no
  spaces after its commas ("Proposal,10,43000000") holds no figure that the
  check reads. A figure that only a script of the model printed fails,
  also when it is true. A derive pool holds
  the newest 500 figures of each kind, and 200 of one result at most. Each
  figure stays a direct source. `share_artifact` shows a file that another
  tool made, and its arguments hold only a path, so the check cannot read
  the numbers of that file. The parser blanks a citation such as "[3]", so a
  count in square brackets is not checked. A four-digit count from 1900 to
  2100 after "by", "from", "(" or "'" still reads as a year. A count glued
  to a colon ("Count:2047") is no figure. A ratio ("4:1"), a fraction
  ("17/29"), an ordinal ("7th") and a number after "#" ("#9") are no
  figures, so their numbers are not checked. A multiplier that is a ratio
  of two tool figures ("1.9x") fails, because no rule derives it. The shown
  text of a card skips prose with an arrow ("Proposal => Negotiation") and
  "return (" as code. `write_artifact` shows the text of `.md`, `.txt`,
  `.html`, `.htm` and `.csv` only, so the numbers of a `.svg`, a `.json` or
  a `.markdown` file are not checked.

**CRM-Q30 · A founder question set for CRM insights (2026-10-17).**

**Owner direction (2026-10-17, in chat).** Founders will ask the AI chat for
insights over their CRM. We must prove that the assistant picks the right
tools and arguments. It must also combine modules correctly and answer with
the right numbers. The set must catch a regression.

**The facts (code check of 2026-10-17, `origin/main` `a8ef53c93`).**

- `evals/crm_note_labels/` and `evals/crm_mapping/` are the pattern. Each has
  synthetic data, checkers, a `--scripted` mode and a row in
  `evals/README.md`.
- `crm_aggregate` (CRM-Q25) needs `group_by` or `group_field`. So a plain
  total is the `total` of a grouped answer. (Changed 2026-10-18: a call can
  give no group, and the answer is one total.)
- A module filter takes one value or a date range only. No filter takes "not
  equal" or a number range.
- The route sorts a value group largest first, and it keeps 50 groups.
- No tool reads the short read of CRM-Q24. Only the Sync health card shows
  it.
- CRM-Q29, a shared function that checks the numbers of an answer, is not on
  `origin/main`.

Done when:

1. `evals/crm_founder_questions/` holds a synthetic dataset in the shape of
   DEWiN. A seeded script makes it, so each run gives the same rows. No row
   comes from a real customer.
2. The dataset has the custom modules Invoices, Payment_Received,
   Payment_Made, Clients, Company and Operator_Associates, with lookups
   between them. Commercials has fields and no record.
3. The dataset has a currency field in INR, `date` fields, and `datetime`
   fields with the offset of Asia/Kolkata. It also has picklists, a boolean,
   a field that every row leaves empty, and fields that some rows leave
   empty.
4. The core Contacts carry the label "Existing Sites" in the profile, with
   custom fields. Notes hang off module records. The profile names the zone
   Asia/Kolkata.
5. About 30 founder questions each have a category, the expected tool calls,
   and the expected facts. Plain Python computes each fact from the dataset.
   Nobody writes the numbers by hand.
6. The categories are: totals, trends by month and quarter in the CRM zone,
   top-N, overdue or unpaid, cross-module, an empty field, two aggregate
   calls, the relabel of Contacts, a note search and a short read. The note
   search question uses `crm_search_notes` (CRM-Q27), and the set marks it
   as such. The short read question expects the answer to flag that the
   connected Zoho user cannot see each record.
7. `--scripted` replays recorded tool calls and answers. It runs the real
   tool functions of `crm_tools.py` on recorded route answers. It needs no
   model and no network, and CI runs it.
8. `--live` asks the real assistant on a local stack, with a seeded
   database. CI does not run it. A person runs it.
9. The checkers score the tool choice and its arguments, and the numbers in
   the answer, against the expected facts. They also score a required flag
   and a forbidden number. A local number check does this until CRM-Q29
   merges. Then the eval moves to the shared function.
10. A unit test runs the scripted set. Mutations prove that a wrong tool, a
    wrong argument, a wrong number and a missing flag each fail a bar.
11. An R8 test loads the dataset into a private database. It sends each
    expected call through the real routes, and it asserts that each answer
    agrees with the Python fact. It skips no question except the note
    search, which needs the embed door.
12. `evals/README.md` gains a row.

Files: a new `evals/crm_founder_questions/`, `evals/README.md`,
`tests/unit/test_crm_founder_questions.py`,
`tests/unit/test_crm_founder_questions_r8.py` and this section. Gate:
AGENT-SAFE. Size: M. Waits for: CRM-Q25, CRM-Q25b, CRM-Q25c and CRM-Q27,
all merged (#1104, #1111). No migration and no flag.

Verify with:

- `uv run python -m evals.crm_founder_questions --scripted`
- `uv run pytest tests/unit/test_crm_founder_questions.py -q`
- `uv run pytest tests/unit/test_crm_founder_questions_r8.py tests/unit/test_crm_aggregate*.py tests/unit/test_crm_agent.py -q`,
  on a private database, with no test skipped.

**Built as (2026-10-17, branch `crm-founder-evals`, in the batch branch
`crm-batch-i2`, not merged).** No
migration and no flag. `evals/crm_founder_questions/` holds the set.

- `dataset.py` makes about 800 rows from the seed `20261017`. "Today" is 15
  October 2026 (`AS_OF`), and no invoice falls due on that day. So "due
  before today" and "due on or before today" give the same rows.
- `questions.py` holds 31 questions in 13 categories. Q30 is the note
  search, and Q31 is the short read.
- A fact names the route answer that gives it, for example the total of
  call 0 or the label of the first group. The scripted run and the R8 test
  both read that selector.
- `scripted_answers.json` holds the tool calls, and an answer with
  placeholders. The runner fills each placeholder from the fact, in a form
  such as `INR 12,34,567`, lakh or crore.
- `recorded_routes.json` holds the answers of the real routes on the seeded
  dataset. The R8 test writes it with `CRM_FOUNDER_RECORD=1`, and each other
  run of the test holds the file to the routes.
- `seed.py` opens no connection. The R8 test runs it on its fixture, and
  `--seed` runs it in `tenant_session(org)` on a database of this machine
  only.
- `--live` drives `orchestrator` through the routing harness, with the real
  specialists and the real CRM mode. Nobody has run it yet.

The build made four choices that the list above does not name.

- The checkers score the GET request of each tool, not the tool name. The
  request is what the route answers, and one call can take many forms.
- A ranked list must name its entries in rank order. A list with the right
  names in the wrong order fails `names`.
- A written number counts only when it is not coarser than 0.5 percent of
  the fact. So "₹1.2 crore" fails for 1,23,45,678, and "₹1.23 crore"
  passes. The fix round below replaced this rule with the rule of CRM-Q29.
- The note search answer of `--scripted` is synthetic, because the search
  needs the embed door.

**The result.** Each of the 30 questions with a route agrees with the real
route on the private database. No fact and no route disagree. The scripted
run passes 31 of 31 questions on each bar. The unit test holds 40 tests,
and 10 of them are mutations that each fail one bar.

**Findings for later work.**

- At build time no tool read `short_by` of CRM-Q24. CRM-Q30b, below,
  closes this. The read tools now give that line, and Q31 needs it.
- At build time CRM-Q29 was on no branch of this one. The fix round below
  closes this. The eval now asks `acb_common.number_check`, and
  `numbers.py` is gone.

**Fix round (2026-10-17, review of Batch I2).** The branch merges
`origin/main` and `crm-answer-check` (CRM-Q29).

- The reviewer made each tool print every figure as 0, and `--scripted`
  still passed 31 of 31. The answer came from the facts, and `agree` read
  the route JSON only. A new bar, `tool_figures`, now finds each number fact
  that a route gives in the output text of the real tools. A test runs the
  reviewer's mutation, and each question with a route figure fails.
- `evals/crm_founder_questions/numbers.py` is gone. The checkers ask
  `acb_common.number_check` through two thin helpers, `states` and
  `states_exactly`. The runner formats with `format_figure` and
  `group_indian`. So "₹1.2 crore" now counts for 1,23,45,678 by the
  precision rule of CRM-Q29.
- `test_no_second_number_check` now reads `evals/` too. `tests/` stays out,
  because its files hold lakh and crore as test input, not as a parser.
- The shared check reads "July 15" as a date. The scripted answer of Q05
  now writes "15 in July".
- Measured. With the money formatter of `crm_aggregate` changed to print
  "INR 0" and each other figure "0", `--scripted` passes 4 of 31 and exits
  1. `tool_figures` fails 27 questions. The 4 that pass have no figure of an
  aggregate: Q22, Q23, Q30 and Q31. On the private database, 569 tests pass
  with no skip.

**Fix round 2 (2026-10-17, the Batch I2 verifier).** The verifier ran the 31
scripted answers through the CRM-Q29 check.

- Seven answers (Q04, Q07, Q08, Q12, Q18, Q24, Q29) wrote paise, and the
  tool prints whole rupees. So they stated a precision that no tool gave.
  A member reads whole rupees, so the answers now write whole rupees, as
  the tool does. The facts keep their paise. The format `inrp` is gone.
- A new bar, `answer_check`, runs `acb_common.number_check.check` on each
  answer. Its sources are the tool output of the run and the question. So
  the eval and the chat check of CRM-Q29 cannot disagree in silence.
- Q21 states the net cash flow, a difference of two tool figures. On this
  branch, CRM-Q29 did not have that rule yet. So that one figure waited
  (`answer_check_waits`), and the report named it under `waiting`. Any
  other figure with no source still failed. A wait that no figure needs
  fails as stale, so the mark goes when the rule lands.
- Q11 wrote its ranks inline ("1. ... 2. ..."), and the check read each rank
  as a figure. The answer is now a list, one rank on each line, as a chat
  answer is.
- Five new tests: the one wait, a figure with no source, paise that no tool
  printed, a wait that covers no other figure, and a stale wait.

**The wait goes (2026-10-17, in the batch branch `crm-batch-i2`).** The
batch branch merges CRM-Q29 fix round 2, which adds the pair rule. So the
Q21 wait went stale, and its test failed, as it must. The wait is gone, and
no figure waits now. The net cash flow passes `answer_check` by the pair
rule. `--scripted` passes 31 of 31, with `answer_check` at 1.0 and an empty
`waiting`.

- Since CRM-Q29 fix round 1, "about" gives a room of 10 percent. So "about
  ₹7 crore" passes for ₹7.06 crore. The rounded-total mutation now writes
  "₹7 crore" with no approximation word, and it fails `numbers` again.
- The tests of the wait now check three things. No figure waits, and the
  net of Q21 has no source but the pair rule. The pair rule does not cover
  a made-up figure in Q21. A test wait on the net goes stale. The unit test
  holds 47 tests.

**CRM-Q30b · The read tools say when Zoho holds more (2026-10-17).**

**Why.** CRM-Q30 found that no CRM tool reads `short_by` of CRM-Q24. Only
the Sync health card shows it, and only an admin reads that card. So the
assistant can give a total that is short, and not say so.

**The facts (code check of 2026-10-17).**

- `routes/crm/sync.py` `_short_by_keys` reads `short_by` from the cursor of
  each core entity and each module. `GET /crm/sync/health` uses it.
- That route needs an admin and Mirror mode. A tool runs as the member, so
  it cannot read the route.
- The card (`syncHealth.ts` `shortReadSentence`) takes Zoho's count from the
  row, or our count plus the gap. The readable count is Zoho's count minus
  the gap.

Done when:

1. One function in `routes/crm/sync.py`, `short_reads(db, org)`, gives each
   key with a short read: Zoho's count, the readable count and the gap. It
   reads the cursors through `_short_by_keys`, and it uses the rule of the
   card for the two counts.
2. `GET /crm/sync/short-reads` serves that list to each member that the CRM
   access rule admits. It holds counts only. A Native org gets an empty
   list. The tenant comes from the session.
3. One helper in `crm_tools.py` reads the route once in each tool call, and
   it gives one line for each matching key, for example: "Note: Zoho holds
   4,947 Payment_Made records, and the connected Zoho user can read 3,003.
   Totals may be short. An admin can widen that user's access in Zoho."
4. `crm_aggregate`, `crm_list_records`, `crm_list_module_records` and
   `crm_list_modules` add the line. A tool that reads one record does not,
   because it gives no total.
5. A failed read of the route adds no line, and the tool answers as before.
6. The docstrings of the tools do not change, so the pinned contract of
   `test_tool_schema_diet.py` does not change.
7. Q31 of `evals/crm_founder_questions/` expects the line in the tool output,
   and the two counts of the line in the answer. A mutation that removes the
   line fails Q31.
8. An R8 test covers the route: the counts, a member who is not an admin, a
   Native org and tenant isolation. A unit test covers the line of each tool
   and the failed read, with a mutation.

Files: `routes/crm/sync.py`, `packages/acb_skills/acb_skills/crm_tools.py`,
`evals/crm_founder_questions/`, `tests/unit/test_crm_short_read_note.py`,
`tests/unit/test_crm_short_reads_r8.py` and this section. Gate: AGENT-SAFE.
Size: S. Waits for: CRM-Q24 and CRM-Q30. No migration and no flag.

Verify with:

- `uv run pytest tests/unit/test_crm_short_read_note.py tests/unit/test_crm_founder_questions.py tests/unit/test_crm_agent.py tests/unit/test_tool_schema_diet.py -q`
- `uv run pytest tests/unit/test_crm_short_reads_r8.py tests/unit/test_crm_founder_questions_r8.py tests/unit/test_crm_sync_health_r8.py tests/unit/test_crm_aggregate*.py -q`,
  on a private database, with no test skipped.
- `uv run python -m evals.crm_founder_questions --scripted`

**Built as (2026-10-17, branch `crm-founder-evals`, in the batch branch
`crm-batch-i2`, not merged).** No
migration and no flag.

- `sync.short_reads(db, org)` reads the cursors through `_short_by_keys`.
  With no gap it runs one statement and stops. With a gap it reads the last
  run, and it counts our rows only for a key that the run did not count.
- `GET /crm/sync/short-reads` sits on the shared CRM router, behind
  `require_crm_mirror`, as each other sync route is. A Native org gets an
  empty list.
- `crm_tools._short_note` is the one helper, and `_short_line` writes the
  one sentence. `crm_list_modules` adds a line for each module with a gap.
  The other three tools add the line of their own entity or module only.
- The helper catches each failure of its read, a refusal included, so a
  failed read changes no answer.
- Two tests of `test_crm_agent.py` read the last call as the aggregate. They
  now assert the two calls in order: the aggregate, then one short read.
- The seed of the eval writes the cursor of `Payment_Made` with a gap of
  58. Q31 now needs the line in the tool output and both counts in the
  answer, and it forbids no number. The checkers gain the bar `tool_text`.
  The agreement leaves the short-read call out of the call index, and a
  fact reads it as `("short", key, field)`.

**The result.** The unit test of the tools holds 11 tests. A mutation that
drops `+ note` from the end of `crm_aggregate` fails
`test_a_module_tool_adds_the_line[crm_aggregate]`. The R8 test holds
4 tests. The scripted run passes 31 of 31 questions on each of the seven
bars. The mutation that takes the line out of the tools fails Q31 only.

**Not changed.** The Sync health card keeps its own copy of the rule of
the two counts (`syncHealth.ts`). A later slice can make the card read
`zoho_count` and `readable` from this route.

**CRM-Q30c · The read tools say how old the mirror is (task 3868,
2026-11-22).**

**Why.** Task 3729 found that the CRM chat answered billing questions from
the Zoho mirror, and did not know how old the mirror of the module was. A
member could not tell a held or stale module from a fresh one.

**The facts (code check of 2026-11-22).**

- The sync reads each core entity on each run, every 10 minutes. A generic
  module reads its changes at most once an hour (`MODULE_READ_EVERY`). A
  module that hides `Modified_Time` reads only at its full re-read, once in
  24 hours.
- The end of each read writes `checked_at`, the start of its run, into the
  changed cursor (`engine._changed_pass`). A page that is not the last page
  writes a state with no `checked_at`. So a read in progress has no stamp.
- `_mark_unavailable` writes `checked_at` too, as the time of the refused
  ask. That stamp is not a read.
- The sync holds a large first import (`crm_sync/holds.py`,
  `crm_settings.sync_holds`). It skips a held generic module before any
  write, so that module has no cursor row.

Done when:

1. One function in `routes/crm/sync.py`, `mirror_ages(db, org)`, gives each
   core entity that is not an activity and each generic module: the count
   key, the Zoho API name, `checked_at`, `held` and `unavailable`. It reads
   the cursors through `runs.read_cursors` and the holds through
   `holds.read`, and it writes no SQL of its own. `_cursor_key` is the one
   key rule, and `_short_by_keys` uses it too.
2. `checked_at` is None for an unavailable module and for a module with no
   finished read on record. A held key with no cursor row is in the list.
3. `GET /crm/sync/mirror-age` serves that list to each member that the CRM
   access rule admits. It holds times and marks only. An org off
   `CRM_MIRROR_AGE_ORGS` gets an empty list, and no session opens. A Native
   org gets an empty list. The tenant comes from the session.
4. `_short_note` adds the age line of each key of the call, after the
   short-read lines. A call with no key (`crm_list_modules`) adds none.
   `mirror_age_on` asks `flags.mirror_age_allowed` with the org of the run
   first, so a dark org sends no request.
5. The lines: "Invoices were last read from Zoho 3 hours ago.", "Invoices
   are held, so they may be old.", "Invoices are not available in Zoho now,
   so they may be old." and "Invoices have no finished read from Zoho on
   record, so they may be old or partial." Unavailable wins over held, and
   held wins over the age. Under 2 hours the module is fresh and adds
   nothing. Hours count up to 48 hours, then days.
6. A failed read adds no line. No tool argument and no docstring changes, so
   the pinned contract of `test_tool_schema_diet.py` does not change.
7. Unit tests cover the flag, the route states and the line of each state,
   with a mutation for each.

Files: `routes/crm/sync.py`, `routes/crm/flags.py`,
`packages/acb_skills/acb_skills/crm_tools.py`,
`packages/acb_common/acb_common/settings.py`, the CRM manifest,
`env_guard.PLATFORM_ENV_NAMES`, `.env.example`,
`docs/flag_reload.md`, `tests/unit/test_crm_mirror_age.py`,
`tests/unit/test_crm_mirror_age_note.py`, `tests/unit/test_flag_reload.py`
and this section. Gate: AGENT-SAFE. Size: S. Waits for: CRM-Q30b. No
migration. The flag is `CRM_MIRROR_AGE_ORGS`, empty by default, and a name
in it spends nothing, so its flip is `enforcement-flip`.

Verify with:

- `uv run pytest tests/unit/test_crm_mirror_age.py tests/unit/test_crm_mirror_age_note.py tests/unit/test_crm_short_read_note.py tests/unit/test_crm_agent.py tests/unit/test_tool_schema_diet.py tests/unit/test_crm_ui_actions.py -q`
- `uv run pytest tests/unit/test_flag_reload.py -q`
- ⚠️ On 2026-11-22, `main` serves `GET /crm/fields-search` (CRM-Q34-6) with
  no row in the CRM manifest. So 3 tests of `test_crm_ui_actions.py` fail on
  `main` too. The row of `/crm/sync/mirror-age` passes. The file is a
  `process` fence, so it warns in build.

**Built as (2026-11-22, task 3868, not merged).** Dark, no migration.

- The route needs `require_crm_mirror`, and it asks `mirror_age_allowed`
  before the session opens.
- A read in progress after the first import also has no stamp, so it gets
  the line of no finished read. The line says "old or partial", which is
  true for a first import and for a read in progress.
- No R8 test covers the route yet. The unit test proves the shape that the
  route builds from the rows of the two readers.

**Not changed.** The tools that read one record (`crm_get_record`,
`crm_get_module_record`) call no `_short_note`, so they add no age line. An
overlaid slot answers from its module, but the key of the note is the slot.
So a held module that plays a slot adds no line.

#### 18.11.3 Verification

- `bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"`
- `uv run pytest tests/unit/test_crm_aggregate*.py tests/unit/test_crm_note_labels*.py tests/unit/test_crm_digest*.py tests/unit/test_crm_mirror_run_tools.py -q`,
  with no test skipped. CRM-Q28 added `test_crm_digest*.py` on 2026-10-17.
- `uv run pytest tests/unit/test_email_decide_shadow.py tests/unit/test_email_decide_questions.py tests/unit/test_feed_decide.py -q`.
  The email and My Day features must behave as before.
- `uv run python -m evals.crm_note_labels.run --scripted`
- `uv run python scripts/affected_tests.py --run`
- CRM-Q29: `uv run pytest tests/unit/test_number_check.py tests/unit/test_number_check_invented.py tests/unit/test_crm_answer_check.py tests/unit/test_crm_answer_check_executor.py -q`.
  These suites need no database.
- CRM-Q27 and CRM-Q28 add their new suites to the pytest line above, with no
  test skipped. CRM-Q28 also runs
  `npx tsc --noEmit && npx vitest run src/app/crm` in `workbench/control_plane`.

### 18.12 Batches for 2026-10-17

**Status (2026-10-17).** Batch I: CRM-Q25 merged (#1104). CRM-Q24,
CRM-Q25b, CRM-Q25c and CRM-Q27 were built on the batch branch
`crm-batch-i`, with a fix round on 2026-10-17, and merged as #1111
(`d72f92184`). Batch I2: CRM-Q28 (migration 281), CRM-Q29 with its two
fix rounds, CRM-Q30 and CRM-Q30b were built on 2026-10-17. They are in the
batch branch `crm-batch-i2`, merged as #1116, and dark. CRM-Q29 fix round 3
is merged as #1120, and fix rounds 4 to 7 are built on `crm-answer-check-r4`, not merged. The owner flip of
CRM-Q26 is not done. Batch M: CRM-Q17a-1b, CRM-Q17a-2, CRM-Q18-1b, CRM-Q18-2, CRM-Q18-3,
CRM-Q19 and CRM-Q20-1 are built on the batch branch `crm-batch-m`, and
CRM-Q20-2 on `crm-q20-2-suggestions` from it. None is merged. CRM-Q20-3 is
a stub. The spec audit of 2026-10-16 gave GO-NARROWED for both batches, and
this section carries its narrowings.

Two batches run on 2026-10-17. Inside a batch, a slice starts when each slice
that it waits for has merged. Slices of one order number can run at the same
time. Each slice takes its migration number at build time and checks it
again at merge (R1). CRM-Q18-3, CRM-Q27 and CRM-Q28 each need one.

**A narrow reviewer.** A slice that touches money, credits, tenancy or the
sync engine gets a reviewer of its own for that one risk. That reviewer runs
beside the usual diff review, not in its place. The tables name the risk.

#### 18.12.1 Batch M, the mapping

| Order | Ticket | Waits for | Narrow reviewer |
|---|---|---|---|
| 1 | CRM-Q18-1b | CRM-Q18-1 (merged) | Locks and tenancy: the plan lock, the start over |
| 1 | CRM-Q17a-1b | CRM-Q17a-1 (merged) | The sync engine: the fill step, its cost, and "never hide a filled column" |
| 2 | CRM-Q17a-2 | CRM-Q17a-1. Best after CRM-Q17a-1b | The sync engine: it edits `crm_sync/engine.py` and `routes/crm/export.py` |
| 2 | CRM-Q18-2 | CRM-Q18-1b | None. The `visual-review` skill |
| 2 | CRM-Q18-3 | CRM-Q18-1b and CRM-Q17a-1b | The sync engine: what a rule writes into a fixed column |
| 3 | CRM-Q19 | CRM-Q18-1b and CRM-Q18-3 | The sync engine: the one path of a rule value. Tenancy: the preview route |
| 4 | CRM-Q20-1 | CRM-Q19 | Credits: the decide calls, the token cap and the payer |
| 5 | CRM-Q20-2 | CRM-Q20-1 | Tenancy: `overlays` on `GET /crm/mode` names only the modules of the bound org. The overlay itself only changes where a rail row points |
| Later | CRM-Q20-3 | CRM-Q20-2, CRM-Q25 and CRM-Q31-2 | Specified on 2026-10-17 in §18.13. Not in this batch |

**Why this order.**

- CRM-Q18-1b and CRM-Q18-3 both edit `core.FIELD_RULE_LOCK_SQL`. CRM-Q18-1b
  goes first, because it is the smaller change and a fix.
- CRM-Q18-3 reads `empty_columns`, and CRM-Q17a-1b changes what that gives
  for a stale entity.
- CRM-Q18-3 and CRM-Q19 both edit `mapping.apply_field_rules` and
  `crm_sync/field_rules.py`, so CRM-Q19 goes after CRM-Q18-3.
- CRM-Q20 is the largest piece. If the day ends first, CRM-Q20 moves to the
  next batch, and nothing else waits for it.
- No slice of batch M flips a flag. A flip of `CRM_FILL_RANK_ORGS` is
  `enforcement-flip`. A flip of a `crm.map_*` mode waits for the open
  question of CRM-Q20.

**Which slices were dispatchable (check of 2026-10-16).**

| Ticket | Dispatchable before this edit? | What this edit added |
|---|---|---|
| CRM-Q17a-2 | Yes | Nothing. The column limit of item 2 is `MAX_COLUMNS` (5, `lib/fields.ts`). Item 1 hides little until CRM-Q17a-1b ships |
| CRM-Q18-2 | No. One sentence, and no done-when list | Items 1 to 10, Files, gate and size |
| CRM-Q18-3 | No. Item 2 needs a mark on the rule that the code cannot find later | Items 3 to 9, the gate, the size and the migration |
| CRM-Q19 | No. No Files line and no verification. Item 2 can read as an L, and item 4 names no count | The narrowed items 1 to 8, Files and verification |
| CRM-Q20 | No. The wrong feature tuple after CRM-Q26, no kinds of rule, M + M with no split, and no Files line | The three kinds, the overlay read path (option A), the modes, the gate by `mode_for`, the schema hash, the split into CRM-Q20-1, CRM-Q20-2 and the stub CRM-Q20-3, Files, and one open question |

#### 18.12.2 Batch I, the insights

| Order | Ticket | Waits for | Narrow reviewer |
|---|---|---|---|
| 0 | CRM-Q25 | Nothing. It merges first, from `crm-insights` | Its own reviews are done |
| 1 | CRM-Q24 | Nothing | The sync engine: the drop tally, the recovered count and `ZohoTieTooWide` |
| 1 | CRM-Q25b | CRM-Q25 | None |
| 1 | CRM-Q25c | Nothing | None |
| 1 | CRM-Q26 on | The owner | Credits. An owner act, not a build |
| 2 | CRM-Q27 | CRM-Q26 (merged) and CRM-Q25 | Tenancy: the new table, RLS, and a search that never crosses orgs. Money: vendor spend with no credit row. The sync engine: the step after each run |
| 3 | CRM-Q28 | CRM-Q25, CRM-Q25b and CRM-Q27 | Credits: the spend of the top tier. Tenancy: numbers for the whole org, read only behind `require_crm_access`. The number check of item 9 |

**CRM-Q26 on.** This is an owner act. An agent prepares it and stops.

1. The owner puts the org id in `CRM_DECIDE_ORGS`.
2. The owner adds `crm.note_labels=shadow` or `crm.note_labels=on` to
   `DECIDE_FEATURE_MODES`. That setting holds the mode for each org in the
   list.
3. The check: the next sync run of the org logs a `crm.note_labels` line
   with counts, and `crm_note_labels` gains rows.

`shadow` and `on` store the same rows, and no route reads them in either
mode (CRM-Q26 item 9). So `on` changes one thing only: CRM-Q28 item 7 reads
the labels in `on` and not in `shadow`. The `enforcement-flip` grant does not
cover this flip (§18.11.2).

**Why this order.**

- CRM-Q25b and CRM-Q28 need the code of CRM-Q25, and CRM-Q28 needs the CRM
  zone of CRM-Q25b.
- CRM-Q27 needs only the code of CRM-Q26, which is on `main`. The CRM-Q26
  step does NOT run while its mode is `off`, because `scheduler.start_labels`
  then starts nothing. So CRM-Q27 item 6 starts its own step when the label
  mode is `off`, and CRM-Q27 does not wait for the flip.
- CRM-Q27 waits for CRM-Q25, and CRM-Q28 runs after CRM-Q27, because of the
  files they share (below).

#### 18.12.3 The files that two slices share

A slice that merges second takes the first one's change of a shared file,
and runs the verification of both slices again.

| File | Slices |
|---|---|
| `crm_sync/engine.py` | CRM-Q17a-2, CRM-Q19, CRM-Q24 |
| `routes/crm/sync.py` and `SyncHealthCard.tsx` | CRM-Q19, CRM-Q24 |
| `routes/crm/fields.py` | CRM-Q17a-2, CRM-Q25 |
| `core.FIELD_RULE_LOCK_SQL` in `routes/crm/core.py` | CRM-Q18-1b, CRM-Q18-3 |
| `mapping.apply_field_rules` and `crm_sync/field_rules.py` | CRM-Q18-3, CRM-Q19 |
| `core.RESET_TABLES` and `settings._RESET_DELETES` | CRM-Q18-1b reorders them. CRM-Q27 and CRM-Q28 each add a table |
| `crm_sync/scheduler.py` | CRM-Q20-1, CRM-Q27, CRM-Q28 |
| `routes/crm/settings.py` | CRM-Q18-1b (the reset tuple), CRM-Q20-2 (`GET /crm/mode`), CRM-Q27 and CRM-Q28 (the reset tuple) |
| `routes/crm/mapping_plans.py` | CRM-Q18-1b, CRM-Q18-3, CRM-Q19, CRM-Q20-1 |
| `acb_common/settings.py`, `routes/crm/flags.py`, the generated phases and `work_plan.md` §6 | CRM-Q27, CRM-Q28 |
| `crm_tools.py`, `addendum.py` and `test_tool_schema_diet.py` | CRM-Q25, CRM-Q25b (`crm_tools.py` only), CRM-Q27 |

**The flips that this batch leaves to the owner.** A name in
`CRM_DECIDE_ORGS`, the mode of `crm.note_labels`, a name in
`CRM_NOTE_SEARCH_ORGS`, a name in `CRM_DIGEST_ORGS` and, later, a name in
`CRM_DIGEST_EMAIL_ORGS`. Each one spends money or reaches a person.

### 18.13 The mapping reaches the AI (CRM-Q31, CRM-Q20-3, 2026-10-17)

**Status (2026-10-17).** Built, merged as #1122, dark: CRM-Q31-1 to CRM-Q31-3
and CRM-Q20-3a (see "Built" below). CRM-Q20-3b is specified, not built.
CRM-Q31-4 is absorbed into CRM-Q32 (§18.14.6). The spec was verified against code at
`origin/main` `4a0a41c24`, with Batch M (#1112) merged. Verified against
DEWiN's production data on 2026-10-17, read only and counts only (§18.13.2).

**Built (2026-10-17).** CRM-Q31-1, CRM-Q31-2, CRM-Q31-3 and CRM-Q20-3a are
built on `crm-batch-ai`, not merged, dark. `CRM_CATALOGUE_ORGS` ships empty,
and `crm.map_catalogue` starts `off`. CRM-Q20-3a reads an overlay only after
an admin approves a role, and no org has one. CRM-Q31-4 and CRM-Q20-3b wait.

**Migrations.** No slice needs one. A slice that finds a need takes the next
free number at build time, and checks it again at merge (R1). Batch I2 takes
281.

**The answer in one paragraph.** A founder asks "what is our revenue this
quarter?". Today the chat model sees 17 module names, with no purpose and no
field that it can trust as the amount or the date. An approved overlay
changes only the rail (§18.9.6, the read path, item 5). CRM-Q31 gives the
model a catalogue: what each module is for, its key fields by meaning, and
its links. Code answers most of it at 0 tokens, and the decide tier answers
the rest.

CRM-Q20-3 makes `GET /crm/aggregate` and the AI tools read the module of an
approved overlay.

**Owner direction (2026-10-17, in chat).** Founders chat with their CRM, and
get reports and answers at once. A better map of the modules must make the
answers of the AI better.

#### 18.13.1 What the code does today

Frontend paths in §18.13 are relative to `workbench/control_plane/src/app/crm/`.
Gateway paths are relative to `apps/services/gateway/gateway/`, and package
paths to `packages/`.

| Fact | Anchor |
|---|---|
| A tool description is a static docstring, the same for each org. The schema test pins the parameters of each CRM tool. So no text of one org can go into a tool description | `acb_skills/crm_tools.py:433-1170`, `tests/unit/test_tool_schema_diet.py:55-108` |
| `crm_list_modules` answers the label, the API name and the record count of each module, and nothing more | `crm_tools.py:1024-1040` |
| `crm_list_fields` and `crm_list_module_records` give the key, the type and the use of each field. The model must guess which currency field is the amount | `crm_tools.py:500-541`, `crm_tools.py:1070-1082` |
| On a module, the aggregate refuses `sum_amount` and `weighted` ("A module has no amount") | `routes/crm/aggregate.py:322-323` |
| On a module, the aggregate groups by `owner`, `created_month` or `updated_month`, or by one field that the call names by its key | `aggregate.py:154-163` |
| `field_sql.module_scope` reads the field definitions of the module. Each name goes through `FieldScope.ref` | `routes/crm/field_sql.py:146-155`, `field_sql.py:216-223` |
| A snapshot of the plan keeps an item of an unknown kind as it is (`split_rules`). `kind_key`, `check_kinds` and `merge_kinds` know `role`, `target` and `stage` only | `routes/crm/mapping_plans.py:281-298`, `mapping_plans.py:357-455` |
| `commit` is the one approve. A draft and a restore pass their whole snapshot to it | `mapping_plans.py:592-644` |
| `approved_overlays` reads the approved `role` items, and `GET /crm/mode` serves them to each member | `mapping_plans.py:756-774`, `routes/crm/settings.py:338-357` |
| Rule 2 of the kinds gives the deal slot no `amount`, no owner and no parent target | `crm_sources/zoho/mapping.py:595-601`, §18.9.6 "Not in this slice" |
| The pipeline has three features. A run stops at 20,000 estimated tokens or 12 requests. An org has 40 requests in a UTC day | `crm_sync/map_pipeline.py:107-148` |
| The pipeline loads only the items of its three kinds from the approved plan | `map_pipeline.py:1410-1416` |
| A lookup names its target module in `crm_field_defs.options.lookup_module` | `routes/crm/modules.py:278-289`, `modules.py:305-321` |
| The run assembly reads `GET /crm/mode` as the member, only to drop the record write tools | `orchestrator/_tool_injection.py:1456-1490` |
| The CRM section of the addendum names the tools in four lines, with no data of the org | `acb_skills/addendum.py:398-402` |
| A test proves that no core reader names the plan or the overlay. A second test proves that each core reader gives the same answer with and without a role | `tests/unit/test_crm_map_suggest_r8.py:339-356`, `test_crm_map_suggest_r8.py:391-405` |

#### 18.13.2 DEWiN's real shape (production, 2026-10-17, counts only)

Read with `BEGIN READ ONLY` and `ROLLBACK`, with the org in the predicate of
each statement. No record value, name, email or phone was read out.

- **Core.** 0 companies, 805 contacts, 59 leads, 0 deals and 17,519
  activities. Zoho names Contacts "Existing Sites". Accounts and Deals are off.
- **Modules.** The profile lists 25 generic modules, and 17 of them hold
  records. Those 17 have 871 field definitions in all. The records by module:

  | Module | Records |
  |---|---|
  | Invoices | 30,177 |
  | Payment_Received ("Collection") | 8,681 |
  | Outstanding | 3,623 |
  | Payment_Made | 3,003 |
  | Operator_Associates | 871 |
  | Asserts | 100 |
  | Partners, Clients, POCs, Airwave and Circles | 24, 19, 18, 15 and 11 |
  | Products, Branches, Bills, Operators, Company and Vendors | 9, 7, 7, 4, 1 and 1 |

- **Standard modules.** 10 of the 25 are standard Zoho modules. Of them, only
  Invoices, Products and Vendors hold records. Commercials, Quotes and
  Sales_Orders hold 0.
- **Links.** 28 lookups link a module to another module or to a core entity.
  Invoices links to Clients, Contacts and Operators. Payment_Received links to
  Invoices, Operators and Contacts. `Owner`, `Created_By` and `Modified_By`
  name no module.
- **No single amount is sure by code in the large modules.** Invoices has 60
  currency fields, and 10 of them are over 50% filled. It has no
  `Grand_Total`, because DEWiN removed the standard fields. Operator_Associates
  has 12 currency fields over 50%. Payment_Received splits each payment into
  IP, Rent and EB parts, and each part is about 50% filled.
- **Code answers some parts.** Invoices has one date field named like its
  module (`Invoice_Date`, 100%). Outstanding has one currency field
  (`Outstanding_Amount`, 100%). Bills has a field named `Total`.
- **No status is sure by code.** Invoices has `Status` (42%) and `Status3`
  (63%). Operator_Associates has `Site_Status` (100%) and `RFAI_Status` (94%).
- **A fill can be missing.** Payment_Received has no fill numbers yet. It
  waits in `pending` of the cursor `zoho:fill_rank`. So a rule that needs the
  fill must also work without it.
- **The plan.** DEWiN has version 1, approved, with 0 items. The cursor row
  `zoho:map_pipeline` exists.
- **Dates.** The invoice dates run from 2023 to 2026. 13,161 invoices are
  dated in 2026.

So the model must know three facts. "Collection" is money in. Invoices is
what the org billed. And each of them has one field for the amount and one
for the date.

Code can answer about half of it. The decide tier answers most of the rest.
A part that stays unsure stays empty, and the answer of the model says so.

#### 18.13.3 Scope and non-goals

**In scope.**

1. A catalogue of each core entity and each mirrored module (CRM-Q31). It
   holds the purpose, the key fields by meaning, and the links.
2. The key fields in the typed aggregate (CRM-Q31). A total then picks its
   amount and its date by meaning.
3. The overlay in `GET /crm/aggregate` and in the AI tools (CRM-Q20-3a).
4. The overlaid board, with an "Unsorted" lane (CRM-Q20-3b).

**Not in scope.**

- A model that writes SQL, or a number that comes from a model. §18.11.1
  stays.
- A join of two modules in one aggregate ("revenue by the industry of the
  client"). A group by one lookup works today.
- A fiscal year. "This quarter" is the same three months in a calendar and in
  an Indian fiscal year. The `quarter` bucket keeps its calendar label
  (`2026-Q2`).
- The links of a core entity. A core lookup stores no target module today.
- Promote (CRM-Q21), and a write to Zoho.
- A tool description or a system prompt with the data of one org.

#### 18.13.4 The catalogue (CRM-Q31)

**One entry for each core entity and each mirrored module.**

| Part | What it is | Who answers |
|---|---|---|
| `purpose` | One word of the fixed list below | Code, then the decide tier |
| `amount` | The main money field of a record | Code, then the decide tier, or none |
| `date` | The main business date of a record | Code, then the decide tier, or none |
| `status` | The field that holds the status or the stage | Code, then the decide tier, or none |
| `parent` | The lookup to the customer of the record | Code, then the decide tier, or none |
| `name` | The name of a record | Code only: `display_field` of the profile |
| `owner` | The owner of a record | Code only: `crm_module_records.owner_email` |
| `links` | Each lookup and its target module | Code only: `options.lookup_module` |
| `records` | The count of mirrored records | Code only |

**The fixed list of purposes.** These are the options of each purpose
question. `catalogue.PURPOSES` holds them in this order.

| Word | Meaning |
|---|---|
| `customer_company` | A company that buys from the org |
| `customer_site` | A site, a branch or a place of a customer |
| `person` | A person at a company |
| `lead` | A possible customer who is not qualified yet |
| `deal` | A sale in progress: a deal, an opportunity, a quote or an offer |
| `contract` | An agreement, an order or a subscription that runs for a time |
| `invoice` | A bill that the org sends to a customer |
| `payment_in` | Money that a customer paid to the org |
| `receivable` | Money that a customer still owes to the org |
| `payment_out` | Money that the org paid or must pay: a payment, an expense or a vendor bill |
| `product` | A thing or a service that the org sells |
| `asset` | Equipment or property that the org owns or runs |
| `vendor` | A company that sells to the org |
| `partner` | A company or a person that works with the org and is not a customer |
| `activity` | A task, a call, a meeting or a visit |
| `reference` | A list that other modules point to, such as the regions of the org |
| `other` | None of these |

**The money purposes.** `deal`, `contract`, `invoice`, `payment_in`,
`receivable` and `payment_out` hold money or time. Only an entry with one of
them gets `amount`, `date`, `status` and `parent`. Each other entry gets
`name`, `owner` and `links` only. So a reference list costs no question.

**Code answers first, at 0 tokens.** `crm_sync/catalogue.py` holds these
rules as pure functions. The read route and the pipeline call the same
functions, so they give the same answer.

1. **A core entity** keeps its fixed purpose: Leads is `lead`, Contacts is
   `person`, Accounts is `customer_company` and Deals is `deal`. Its key
   fields are its fixed columns. A core entity whose source label is not its
   standard name gets one purpose question. On DEWiN, Contacts is "Existing
   Sites".
2. **A standard Zoho module** takes its purpose from its API name.
   `catalogue.STANDARD_PURPOSES` holds the map:

   | API name | Purpose |
   |---|---|
   | Invoices | `invoice` |
   | Quotes | `deal` |
   | Sales_Orders | `contract` |
   | Purchase_Orders | `payment_out` |
   | Products | `product` |
   | Price_Books and Solutions | `reference` |
   | Vendors | `vendor` |
   | Cases | `activity` |
   | Campaigns | `other` |

3. **A custom module** can take a purpose from its name. Its whole label or
   API name must be a name of `catalogue.PURPOSE_WORDS`. Examples:
   "Payment Received" and "Collection" are `payment_in`. "Payment Made",
   "Expense" and "Bill" are `payment_out`. "Outstanding" and "Receivable" are
   `receivable`. "Client" and "Customer" are `customer_company`. This is the
   rule of `SLOT_WORDS` (`map_pipeline.py:165`): "Clients" matches, and
   "Client Visits" does not.
4. **A module that plays a slot** takes the purpose of the slot from its
   approved `role` item. The role wins over each other answer.
5. **A module with 0 records** gets no question. It keeps the answer of code,
   or no purpose.
6. **`amount`.** A currency field with a standard name, filled 50% or more:
   `Grand_Total`, `Amount`, `Total`, `Total_Amount` or `<Singular>_Amount`.
   Else the one currency field that is filled 50% or more. Else a question.
7. **`date`.** A date field named `<Singular>_Date`, filled 50% or more. Else
   the one date or datetime field filled 90% or more. The system times
   `Created_Time`, `Modified_Time`, `Last_Activity_Time` and
   `Unsubscribed_Time` never count. Else a question.
8. **`status`.** The one select field named `Status`, `Stage`,
   `<Singular>_Status` or `<Singular>_Stage` that is filled 50% or more. Else
   a question.
9. **`parent`.** The one lookup to a `customer_company` entry. Else the one
   lookup to a `customer_site` or a `person` entry. Else a question.
10. **No fill.** A rule that needs the fill skips a module with no fill row.
    The pipeline then uses the share of its 200-record sample, as step 1 does
    (`detail_module`, `map_pipeline.py:1511`).

**The decide tier answers the rest.** One new feature, `crm.map_catalogue`,
runs inside the mapping pipeline of CRM-Q20-1. So the payer, the day counter,
the cache, the park rule and the caps are the ones of that pipeline.

- **The purpose request.** One request holds the purpose question of each
  entry that code left open, at most 16 questions to a state
  (`decide_features.QUESTION_LIMIT`). The state names each entry by path
  (`modules.m3`). It holds the label, the record count, the count of fields
  and the labels of the 8 most filled fields.
- **One key-field request for each money entry** with an open part. It holds
  at most 4 questions: `amount`, `date`, `status` and `parent`. The
  candidates are the fields of the right type with a fill above 0, the most
  filled first, at most 40 (`MAX_CANDIDATES`). The state names each field by
  path (`fields.f7`): its label, type, fill, distinct count, pattern class and
  lookup target.
- **The rules of §18.9.4 hold.** A first question copies no value. A re-ask
  goes once, under 0.75 or with its top two within 0.15, with 5 masked
  samples (`map_pipeline.masked`). A person's email, phone or name goes as its
  pattern class only.
- **None beats a wrong answer.** An answer that stays unsure leaves the part
  empty. The guidance of each question says so, as `_TARGET_GUIDANCE` does.
- **The cache.** The keys are `catalogue:purposes` and
  `catalogue:<ApiName>` in the cursor row `zoho:map_pipeline`. The hash holds
  the metadata of each field (key, label, type and lookup target), the fill in
  steps of 10%, the purpose and the mode. A run on an unchanged schema asks
  nothing.
- **The order.** `_catalogue()` runs after `_module` and `_shadow`, last in
  `Pipeline.run`. So the mapping of CRM-Q20-1 spends first, and the catalogue
  never takes its budget.
- **The caps.** The catalogue step counts on its own counters:
  `CATALOGUE_TOKENS` 24,000 estimated input tokens and `CATALOGUE_REQUESTS`
  12 for each run. It does not count on `TOKEN_CAP` (20,000) and
  `RUN_REQUESTS` (12) of the run (`map_pipeline.py:857-862`). It shares
  `DAILY_REQUESTS` (40) and its Redis counter with the mapping.
- **A cap stop is local.** Past a catalogue cap, the catalogue step stops and
  keeps each key that it finished. The run then ends normally. A stop of the
  payer still ends the whole run: `daily_cap`, `member_left`, `cooldown`,
  `stopped` and `no_answer`.
- **The worst case of one run** is 44,000 estimated tokens and 24 requests.
  The mapping takes at most 20,000 and 12. The catalogue takes at most
  24,000 and 12. The run stays under `DAILY_REQUESTS` (40).
- **`shadow`** asks only the questions of the answer key below, writes
  nothing, and logs the asked and agreed counts.
- **`on`** writes `catalogue` items through `mapping_plans.apply_catalogue`.

**The shadow answer key.** The pipeline asks these questions as if code did
not know the answer. The log line holds counts only.

- **Purpose.** Each standard Zoho module of code rule 2 that holds records,
  and each core entity with its standard label that holds records. On DEWiN:
  Invoices, Products, Vendors and Leads, 4 questions.
- **Key fields.** The standard fields of a standard module, when the module
  has them filled 50% or more. Invoices: `Grand_Total`, `Invoice_Date`,
  `Status` and `Account_Name`. Quotes: `Grand_Total`, `Quote_Stage` and
  `Account_Name`. Sales_Orders: `Grand_Total`, `Status` and `Account_Name`.
  Purchase_Orders: `Grand_Total`, `PO_Date`, `Status` and `Vendor_Name`. On
  DEWiN only `Invoice_Date` and `Status` of Invoices pass, 2 questions.

**Where the catalogue lives: the plan, as a fourth kind.** It is one item of
the kind `catalogue` for each module, in `crm_mapping_plans`. No new table.

```json
{"kind": "catalogue", "module": "Invoices", "purpose": "invoice",
 "amount": "Total_Product_Amount", "date": "Invoice_Date", "status": null,
 "parent": "Clients", "profile_version": 14,
 "by": {"purpose": "code", "amount": "ai", "date": "code",
        "status": "ai", "parent": "ai"}}
```

- A part with `null` was asked, and no answer was sure. An absent part was
  not asked yet.
- A core entry uses the source API name of its module, for example
  `Contacts`. A Native CRM stores no entry, because code answers each part.
- **Rule 4 of the kinds** (`check_kinds`): `purpose` is a word of
  `catalogue.PURPOSES`. Each of `amount`, `date`, `status` and `parent` is a
  field API name or `null`. `by` names `code`, `ai` or `admin` for each part.
  One item for each module: `kind_key` gives `("catalogue", module)`.
- The type of each field needs the field definitions, so the writer checks
  it (`catalogue.problem`). The read leaves out a part whose field is gone or
  has another type, and counts it as `stale`.
- **The read wins in this order:** an `admin` part, then a stored part, then
  the answer of code.

**Why the plan, and what it costs.** The plan is the one store of what
Metorite decided about a source. It has one lock, one history and one Undo.
`split_rules` already keeps an item of a new kind, and `_follow_live`
carries it. The cost is one difference: a catalogue item applies with no
approval, and a plan version is the admin's to approve. Two rules close it.

1. **The catalogue rides the version in use.** `commit` gains the keyword
   `catalogue=None`. Only `apply_catalogue` passes it. With `None`, `commit`
   drops the `catalogue` items of the snapshot that it gets. It puts in the
   `catalogue` items of the approved version in use. The swap lives inside
   `commit`. The reason: the approve route (`mapping_plans.py:1051-1055`)
   and the restore route (`mapping_plans.py:1085-1089`) pass the `others`
   of their snapshot today. So a draft approve, a restore ("Go back") or a
   change of one rule never brings back an old catalogue.
2. **A draft holds no catalogue item.** `write_draft`, `carry_draft` and
   `POST /crm/mapping/plans` leave them out.

`apply_catalogue(db, items, by)` takes the plan lock (`lock_plan`), and
merges the items (`merge_kinds`). It calls `commit` with the field rules of
the version in use, and with the merged items as `catalogue`. So no row of
`crm_field_rules` changes. When an open draft exists, it then moves that
draft onto the new version (`carry_draft`), so a pick by hand stays. With no
open draft, it writes no draft. The pipeline never replaces a part with
`by: admin`.

If the builder finds that one of the two rules cannot hold in the code, the
builder stops and reports. The fallback is a new tenant table with the next
free migration number.

**What applies with no approval, and what waits.**

| Choice | Example | Rule |
|---|---|---|
| A purpose or a key field of a module that stays its own module | "Collection is money in, and no single field is its amount" | Applies with no approval, through `apply_catalogue`. It changes no record and no screen, so it is the row "Changes nothing" of §18.9.4. An admin can change it (CRM-Q31-4) |
| The purpose of a module that plays a slot | Commercials plays Deals | Comes from the `role` item. Waits for the admin, as today |
| A target or a stage of an overlay | Which value of Status is Won | Waits for the admin, as today |
| A key field that the overlay reads | The amount of Commercials | Applies, because a read moves no record. The panel of CRM-Q20-2 shows it beside the role |

**How the catalogue reaches the model.** No new tool, and no change of a
pinned parameter.

- A system prompt block would cost tokens in every run and one more read at
  each run assembly. A tool description is static. A new tool adds its schema
  to every run.
- So `crm_list_modules` answers the catalogue. The model calls it already to
  find a module, and the answer costs tokens only when the model calls it.
- Each entry is one line. It holds the label, the entity or module word, the
  purpose and the record count. Then it holds the key fields by label and
  key, and the links.
- A **money block** follows, built by code from the purposes. Each total of
  the model starts there.

```text
- Existing Sites (entity contacts): customer_site, 805 records.
- Invoices (module:Invoices): invoice, 30,177 records. Amount Total Product
  Amount (Total_Product_Amount). Date Invoice Date (Invoice_Date). Customer
  Clients (Clients -> Clients). Links: Contact_Name -> Contacts, Operators ->
  Operators.
- Collection (module:Payment_Received): payment_in, 8,681 records. Amount: no
  single field. Date Date of Payment Record (Date_of_Payment_Record).
Money: billed in Invoices. Received in Collection. Paid out in Payment Made
and Bills. Owed in Outstanding.
For a total, call crm_aggregate on the module with measure 'sum_amount', and
group_field '@date' with a bucket.
```

- DEWiN has 19 entries, about 1,000 tokens in one answer. The answer of
  today is about 250 tokens. The pages of 50 lines stay.
- The addendum (`addendum.py:398-402`) gains one line. "Before a total over a
  module, call crm_list_modules. Name the module and the fields that each
  number comes from." The default meaning of revenue waits for owner call 2,
  and no slice writes it before the answer.

**How a total uses the key fields.** The aggregate takes four key words on a
module: `@amount`, `@date`, `@status` and `@parent`. A Zoho API name cannot
start with `@`, so a key word never hides a real field. On a module,
`measure=sum_amount` is the `sum` of `@amount`. The answer names the real
field that each key word used.

"What is our revenue this quarter?" on DEWiN, with owner call 2 answered as
recommended:

1. The model calls `crm_list_modules`. The money block says "billed in
   Invoices".
2. The model calls `crm_aggregate` with `entity='module:Invoices'`,
   `measure='sum_amount'`, `group_field='@date'` and `bucket='quarter'`. The
   date range of the quarter goes in `field_filters` (`@date.from`,
   `@date.to`).
3. The route reads `@amount` as `Total_Product_Amount` and `@date` as
   `Invoice_Date`, and SQL makes the sum.
4. The tool says "Invoices, sum of Total Product Amount (the amount) by
   Invoice Date (quarter)", then the number. It makes 2 tool calls and 0
   decide calls.

**An empty core entity points at the module.** In Mirror mode, a total on a
core entity with 0 records can get one more line. The line names each module
of the catalogue with a fitting purpose. Example: "Deals holds no records.
Commercials and Invoices hold sales."

#### 18.13.5 The overlay reaches the readers (CRM-Q20-3)

This replaces item 5 of "The read path of an approved overlay" (§18.9.6) for
two readers: `GET /crm/aggregate` and the AI tools. They serve the founders,
so they go first. Each other core reader stays as it is (the table "Readers
that wait" below).

**One read of an overlay.** A new `routes/crm/overlay.py` holds
`overlay_of(db, org, slot)`. It returns the approved `role` item of the slot
with its `target` and `stage` items, and the catalogue entry of the module.
It returns `None` with no approved role. Like `approved_overlays`, it puts
the org in the predicate, reads through RLS, and names only a mirrored
module.

**The projection in the aggregate.** With an overlay, a core entity of the
slot reads the records of the module. Each piece of SQL lives in
`field_sql.py`, so the fence `test_the_aggregate_holds_no_field_sql` stays
true. With no overlay, the core filters still go through `records.list_query`
only.

| The word of the core entity | On an overlay it reads | When the source is missing |
|---|---|---|
| `count` | `count(*)` of the records of the module | Never missing |
| `sum_amount` | The `amount` target, else the catalogue `amount` | 422 `overlay_no_amount` |
| `weighted` | The amount times the `probability` target over 100, for the values that map to `open` | 422 `overlay_no_probability` |
| `group_by=status` | The field of the `stage` item, in the lane order below | 422 `overlay_no_stage` |
| `group_by=owner` | `owner_email` | Never missing |
| `group_by=created_month` | `ext_created_at` in the CRM zone. A module record keeps Zoho's created time, so the Mirror refusal of a core entity does not apply | Never missing |
| `group_by=updated_month` | `coalesce(ext_modified_at, updated_at)` | Never missing |
| `group_by=close_month` | The `expected_close_date` target, else the catalogue `date` | 422 `overlay_no_date` |
| `group_by=pipeline` or `source` | Nothing | 422 `overlay_unfit` |
| `field`, `group_field`, `field.<key>` | A field of the module, or a key word | 422, as today |
| The filter `owner` | `owner_email` | Never missing |
| The filter `q` | `name` | Never missing |
| The filters `close_from` and `close_to` | The date of `close_month` | 422 `overlay_no_date` |
| The filters `updated_from` and `updated_to` | `coalesce(ext_modified_at, updated_at)` | Never missing |
| The filters `status_id`, `custom.<key>`, `pipeline_id`, `company_id` and `contact_id` | Nothing | 422 `overlay_filter` |

The answer carries `overlay`, for example `{"slot": "deal", "module":
"Commercials"}`. The tool says "Deals come from the module Commercials".

**A status filter stays a sentence.** On an overlaid slot, a `status` filter
gives one sentence, as each other filter that the overlay does not take. It
stays so until this section states two rules of precedence. The `stage` item
would win for `@status`. The `amount` and `expected_close_date` targets
would win for `@amount` and `@date`.

**The lanes of an overlaid slot.** The status group of the aggregate and
the board use one order.

1. Each value of the stage field that maps to `open`. They come in the
   order of the options of the field in Zoho (`crm_field_defs.options`).
2. Each value that maps to `won`, in the same order.
3. Each value that maps to `lost`, in the same order.
4. **Unsorted**: one lane that holds each value with no entry in the stage
   map. It also holds a value that is not an option, and a blank value. It shows
   while it holds a record, also when the member hides empty stages. It is
   never hidden.

`lib/board.ts` `orderLanes` stays the one column order. It gains the lane
type `unsorted`, last in both modes. The "Not sorted" lane of CRM-Q22 item 2
is this lane, with this name.

**The AI tools on an overlaid slot.** Each tool reads `overlays` from
`GET /crm/mode` (`crm_tools.crm_mode` reads the same route).

| Tool | On an overlaid slot |
|---|---|
| `crm_aggregate` | The route answers from the module. A `status` filter gives one sentence, as each other filter that the overlay does not take |
| `crm_list_records` | Lists the module through `/crm/modules/{module}/records`, with `q` and `page`. Each other filter gives one sentence that names `crm_aggregate` |
| `crm_get_record` | Reads `/crm/modules/{module}/records/{id}` |
| `crm_list_pipelines` | Lists the lanes of the stage field in the lane order |
| `crm_report` | `pipeline`: the count and `sum_amount` by status, through the aggregate. `funnel`, `win-loss` and `owners`: one sentence that the report is not available for this slot, and the aggregate call to use |
| `crm_deal_contacts` | One sentence: a module record has no deal contacts, and `crm_get_record` shows its links |
| `crm_stage_dwell` | No change. Mirror mode records no stage change |

**Readers that wait.** None of them changes in CRM-Q20-3.

| Reader | Why it waits |
|---|---|
| `records.list_query` and the list routes | The rail opens the module list (option A) |
| The export (`routes/crm/export.py`) | The member exports from the list that the rail opens |
| Cmd-K search (`routes/shell/search.py`) | A module record is in no search today, for any module. A later ticket adds module records to search for each module |
| The My Day kinds (`aggregate.my_day_rows`) | `deal_quiet` needs a stage clock, and Mirror mode records none. `deal_close_passed` could read the `date` key. It waits until an org uses an overlay |
| The next-activity chips (`core.attach_next_activity`) | The activities of a module record are CRM-Q23 |
| The related lists | A module record shows its links (CRM-Q6b) |
| `reports.py`: funnel, win-loss and owners | They read the stage log and the types of `crm_deal_statuses`. Mirror mode keeps no stage log |

**No org uses an overlay today.** DEWiN has no sure candidate for Deals,
because Commercials holds 0 records (§18.9.2). So CRM-Q20-3 serves no org on
the day it ships, and CRM-Q31 serves DEWiN at once. Build CRM-Q31-1 and
CRM-Q31-2 first.

#### 18.13.6 Tickets

| Ticket | Slice | Gate | Size | Waits for |
|---|---|---|---|---|
| CRM-Q31-1 | The catalogue by code, its read, and `crm_list_modules` | AGENT-SAFE | M | — |
| CRM-Q31-2 | The key words in the aggregate, and `sum_amount` on a module | AGENT-SAFE | S | CRM-Q31-1 |
| CRM-Q20-3a | The overlay in `GET /crm/aggregate` and in the AI tools | AGENT-SAFE | M | CRM-Q31-2 |
| CRM-Q31-3 | The catalogue on the decide tier, and the kind `catalogue` | AGENT-SAFE to build. The flip is OWNER-GATE | M | CRM-Q31-1 |
| CRM-Q31-4 | The admin screen of the catalogue. Absorbed into CRM-Q32-2 and CRM-Q32-3 (§18.14) | AGENT-SAFE | S | CRM-Q31-3 |
| CRM-Q20-3b | The overlaid board and the "Unsorted" lane | AGENT-SAFE | M | CRM-Q20-3a |

**The flips.** A name in `CRM_CATALOGUE_ORGS` spends nothing, so it is the
gate `enforcement-flip`. A name in `CRM_DECIDE_ORGS`, and a mode other than
`off` for `crm.map_catalogue`, spend the org's credits. Each of them is an
owner flip, as §18.11.2 rules for `crm.note_labels`. The `enforcement-flip`
grant does not cover them.

**CRM-Q31-1 · The catalogue by code.** Done when:

1. A new module `gateway/crm_sync/catalogue.py` holds `PURPOSES`,
   `MONEY_PURPOSES`, `STANDARD_PURPOSES` and `PURPOSE_WORDS`. It holds the
   code rules 1 to 10 of §18.13.4 as pure functions. It reads no database and
   calls no model. A unit test proves each rule on synthetic data with
   DEWiN's shape. An agent invents each name, as `evals/crm_mapping/` does.
2. `GET /crm/catalogue` lives in a new `routes/crm/catalogue.py` on the CRM
   router. Each member that the access rule admits may read it. It runs in
   one `_tenant_session()`, and the org comes from the session (R5).
3. It reads the latest profile and the record count of each mirrored
   module. It reads the field definitions and the fill rows of the module
   entities. It reads the `role` and `catalogue` items of the approved plan.
   It returns one entry for each core entity and each mirrored module.
4. An entry holds the label, the entity or module word, `records`,
   `purpose` and `by`. It holds each key field as key, label and type, each
   link as field and target, and `stale`.
5. The body holds no value of `crm_module_records.fields` and no owner
   email. A test seeds records with marked values and proves that no mark
   reaches the body.
6. The whole catalogue is dark behind the new list `CRM_CATALOGUE_ORGS`, in
   every mode. An org outside the list gets 404 `catalogue_off`, in Native
   mode and in Mirror mode. The list ships empty, and `*` means every org.
   `routes/crm/flags.py` gains `catalogue_allowed`, as `fill_rank_allowed`.
7. Inside the list, a Native org gets the four core entities from code.
8. `crm_list_modules` reads `GET /crm/catalogue`, and renders one line for
   each entry and the money block (§18.13.4). On 404 `catalogue_off` it
   answers as today, from `/crm/modules`. So at merge, no org sees a change,
   Native or Mirror. Its parameters do not change, and
   `test_tool_schema_diet.py` stays green with no edit to its pins.
9. The addendum gains the line "Before a total over a module, call
   crm_list_modules. Name the module and the fields that each number comes
   from." It names no default meaning of revenue. Owner call 2 stays open.
10. `routes/crm/catalogue.py` exports one reader, `entry_of(db, org, module)`.
    It returns the entry of one module in the caller's tenant session, or
    `None`. The route and CRM-Q31-2 use it, and no other code reads the
    catalogue.
11. A module with 0 records shows "no records" and no purpose question.
12. An R8 test seeds 25 modules and 1,300 field definitions. The route
    answers 200 under 1 s on the scratch database, and the test asserts it.
13. `test_crm_catalogue_r8.py` seeds two orgs with different modules and
    plans. Each org reads only its own entries, through the route and
    through `entry_of`.

Files: a new `crm_sync/catalogue.py`, a new `routes/crm/catalogue.py`,
`routes/crm/__init__.py`, `routes/crm/flags.py`, `acb_common/settings.py`,
`acb_skills/crm_tools.py`, `acb_skills/addendum.py`, and the new tests
`tests/unit/test_crm_catalogue.py` and `tests/unit/test_crm_catalogue_r8.py`.
Also `tests/unit/test_crm_agent.py`. Gate: AGENT-SAFE. Size: M. Migration:
none.

**CRM-Q31-2 · The key words in the aggregate.** Done when:

1. `field_sql.module_scope` (`field_sql.py:216`) adds `@amount`, `@date`,
   `@status` and `@parent` to `FieldScope.fields`. It reads the entry of the
   module only through `catalogue.entry_of`. Each key word is an alias of the
   real `FieldRef`.
2. A key word joins the scope only when its type fits. `amount` needs a type
   of `MEASURE_TYPES`, and `date` a type of `DATE_TYPES`. `status` needs a
   `select`, and `parent` a `lookup`.
3. A key word with no key field gives 422 `no_key_field`. The message names
   the module and says that `crm_list_modules` names its key fields.
4. On a module, `measure=sum_amount` is the `sum` of `@amount`. `_check`
   (`aggregate.py:322-323`) no longer refuses it. `weighted` stays refused on
   a module.
5. The answer gains `field_label`, and `keys`: each key word that the call
   used, with its real key.
6. The tool line of `crm_aggregate` names the label of the real field. Its
   docstring names the four key words and `sum_amount` on a module. Its
   pinned parameters do not change.
7. The empty core line of §18.13.4 shows on a total of 0 in Mirror mode.
   The tool writes it in `crm_tools.py`, from `GET /crm/catalogue`. The route
   does not.
8. `aggregate.py` holds no read of the catalogue and no alias rule. Both
   live in `field_sql.py` and `routes/crm/catalogue.py`. The two existing fences of
   `test_crm_aggregate.py` stay green, and one new test proves this item.
9. R8: a `sum_amount` on a module equals the `sum` of its real amount
   field. A bucket by `@date` equals the bucket by the real key. A key word
   never reaches the SQL text. The hostile-name test sends `@amount'--`.

Files: `routes/crm/field_sql.py`, `routes/crm/aggregate.py`,
`routes/crm/catalogue.py`, `crm_sync/catalogue.py`, `acb_skills/crm_tools.py`,
`tests/unit/test_crm_aggregate.py` and
`tests/unit/test_crm_aggregate_fields_r8.py`. Gate: AGENT-SAFE. Size: S.
Migration: none.

**CRM-Q31-3 · The catalogue on the decide tier.** Done when:

1. `crm.map_catalogue` joins `CRM_FEATURES`, `REGISTERED` and `ON_FEATURES`
   (`decide_features.py:173-229`), and starts `off`. `map_pipeline.FEATURES`
   holds it, so `modes_now` and `enabled_for` see it.
2. `Pipeline.run` calls a new step `_catalogue()` last, after `_roles()`,
   `_module` and `_shadow`. A module that plays a slot takes the purpose of
   its slot. The step builds no question of a part that code answers.
3. The requests, the state, the re-ask and the rule "none beats a wrong
   answer" follow §18.13.4. A scripted fake of `decide` proves each one.
4. A second run on the same schema makes 0 `ask` calls. A test proves it.
5. The step counts on its own counters, `CATALOGUE_TOKENS` (24,000) and
   `CATALOGUE_REQUESTS` (12). It does not count on `TOKEN_CAP` and
   `RUN_REQUESTS` of the run (`map_pipeline.py:857-862`). The day counter is
   the one of CRM-Q20-1.
6. A catalogue cap stops only the catalogue step, and the step keeps each
   finished key. A payer stop (`daily_cap`, `member_left`, `cooldown`,
   `stopped` or `no_answer`) ends the run. A test proves each cap and each
   kind of stop. One more test proves the worst case of one run: 44,000
   estimated tokens and 24 requests, under `DAILY_REQUESTS` (40).
7. In `shadow` the step asks only the answer key of §18.13.4, and writes no
   item. It logs `crm.map_pipeline.shadow` with `asked` and `agreed` only.
8. In `on` the step writes through `mapping_plans.apply_catalogue`, never
   through a draft.
9. `kind_key` learns `catalogue` only together with a branch of
   `check_kinds` (rule 4) for it. Without that branch, a `catalogue` item
   falls into the `role_missing` check (`mapping_plans.py:416-419`) and
   gives 422. `merge_kinds` knows the kind too, and
   `map_pipeline._approved_items` loads it.
10. `commit` gains the keyword `catalogue=None`, and only `apply_catalogue`
    passes it. With `None`, `commit` swaps in the `catalogue` items of the
    version in use, so the approve route (`mapping_plans.py:1051-1055`) and
    the restore route (`mapping_plans.py:1085-1089`) need no change. An R8
    test makes a draft approve, a restore and a change of one rule. Each
    keeps the catalogue of the version in use.
11. The builder strips `catalogue` items from a draft in each writer of one:
    `write_draft` (`mapping_plans.py:837-840`), `carry_draft`
    (`mapping_plans.py:715-721`) and `POST /crm/mapping/plans`
    (`mapping_plans.py:989-1020`). Each strips them on both sides of its
    `_canonical` compare, so a catalogue change never reads as a draft
    change. `_write` (`map_pipeline.py:1761-1767`) keeps catalogue items out
    of `result.items`, so they never reach `write_draft`. An R8 test proves
    that no draft holds a catalogue item.
12. `rule_count` of `GET /crm/mapping/plans` (`_LIST_SQL`,
    `mapping_plans.py:143`) leaves out `catalogue` items. The Field map card
    shows that count (`components/FieldMapCard.tsx:195` and `:272`). The
    fence is a new R8 test in `test_crm_map_plan_r8.py`: a version with 2
    field rules and 3 catalogue items lists `rule_count` 2.
13. `apply_catalogue` changes no row of `crm_field_rules`, and it keeps the
    picks by hand of the open draft. With no open draft, it writes no draft.
    An R8 test proves each of the three.
14. The pipeline never replaces a part with `by: admin`. A test proves it.
15. `evals/crm_mapping/` gains the expected purposes and key fields of the
    `dewin` schema. A new bar fails on a wrong `amount`. A part left empty is
    not a failure. `uv run python -m evals.crm_mapping --scripted` passes.
16. The payer is the one of CRM-Q20-1 (`_Payer`). A log line holds counts,
    keys of ours and request ids, and never a field name, a label or a value.
17. `work_plan.md` §6 registers the two owner flips.
18. The Field map history gets no new label in this slice. A version that
    `apply_catalogue` writes shows as the history shows a version today.

Files: `gateway/decide_features.py`, `crm_sync/catalogue.py`,
`crm_sync/map_pipeline.py`, `routes/crm/mapping_plans.py`,
`evals/crm_mapping/`, `project-docs/work_plan.md` §6, and the tests
`test_crm_catalogue.py`, `test_crm_map_pipeline.py`,
`test_crm_map_pipeline_r8.py` and `test_crm_map_plan_r8.py`. Gate:
AGENT-SAFE to build. The flips are OWNER-GATE. Size: M. Migration: none.
Narrow reviewer: credits, for the decide calls, the caps and the payer.

**Post-flip check (OWNER-GATE), not part of the build.** After the owner
flips DEWiN to `shadow`, the next sync run logs one
`crm.map_pipeline.shadow` line for `crm.map_catalogue`. A join of its
request ids to `usage_event` gives the measured tokens. The result goes into
this section. An agent prepares the check and stops.

**CRM-Q31-4 · The admin screen.** ⚠️ Absorbed into CRM-Q32 (2026-10-17). A
correction is the same act as an answer, so CRM-Q32-2 builds the PUT below
and CRM-Q32-3 builds the screen (§18.14.6, §18.14.9). The items below stay
the contract of the PUT. Done when:

1. One entry of `lib/settingsSections.ts`, the one list of CRM-C1, shows the
   catalogue. It shows to an admin in Mirror mode, for an org in
   `CRM_CATALOGUE_ORGS`.
2. Each module shows its purpose and its key fields under the Zoho labels.
   No confidence number and no engine word shows. "Metorite chose" and "You
   chose" name the source of each part.
3. An admin changes a part with the shared `SelectButton`.
   `PUT /crm/catalogue/{module}` (admin, Mirror mode) writes it through
   `apply_catalogue`. A field of the wrong type gives 422.
4. Each part of the PUT body takes one of three values:
   - a field API name, or a purpose word: the admin's choice, stored with
     `by: admin`;
   - `null`: the admin says that no field holds this part, stored with
     `by: admin`;
   - `"@auto"`: the admin part goes away, and the stored answer of the
     pipeline or the answer of code shows again. A Zoho API name cannot start
     with `@`, so this value never names a field.

   `null` in a pipeline item still means "asked, not sure". The PUT value
   `"@auto"` is a third value, apart from `null`.
5. The toast of a change has Undo. Undo of a part that Metorite chose sends
   `"@auto"`, so the part never freezes as `by: admin`. Undo of an earlier
   choice of the admin sends that choice again.
6. A new R8 suite `tests/unit/test_crm_catalogue_put_r8.py` proves the PUT.
   A member who is not an admin gets 403. Native mode gets 409. A field of
   the wrong type gets 422. `"@auto"` clears the admin part. An admin of
   org B cannot change the catalogue of org A.
7. The `visual-review` skill runs in light mode, at compact density, with a
   changed accent, and at phone width.

Files: `routes/crm/catalogue.py`, `lib/api.ts`, `lib/settingsSections.ts`,
`components/SettingsCards.tsx`, a new component of the card, a new
`components/crmQ31.test.ts` and a new
`tests/unit/test_crm_catalogue_put_r8.py`. Gate: AGENT-SAFE. Size: S.
Migration: none.

**CRM-Q20-3a · The overlay in the aggregate and the AI tools.** Done when:

1. A new `routes/crm/overlay.py` holds `overlay_of`, as §18.13.5 says.
2. `GET /crm/aggregate` on a core entity whose slot has an overlay reads the
   module through the projection table of §18.13.5. Each refusal is the 422
   that the table names, never a 500.
3. The status group follows the lane order, with one "Unsorted" group.
4. The answer carries `overlay`. With no overlay, the answer is the answer
   of today, byte for byte.
5. The AI tools follow the tool table of §18.13.5. A `status` filter on an
   overlaid slot gives one sentence, as each other filter that the overlay
   does not take. A test proves it.
6. Undo of the role gives the answers of today again.
7. The fences of `test_crm_map_suggest_r8.py` change on purpose:
   `READERS` loses `aggregate.py` and `crm_tools.py`. The same-answer test
   keeps each other reader. It asserts that the aggregate of deals now
   counts the records of the module.
8. A new R8 suite `test_crm_overlay_read_r8.py` covers `count`, and
   `sum_amount` through the catalogue amount. It covers the lane order with
   "Unsorted", `close_month` and the `owner` filter. It covers each 422 of
   the table, and Native mode. It also proves that org B never reads the
   overlay of org A.

Files: a new `routes/crm/overlay.py`, `routes/crm/aggregate.py`,
`routes/crm/field_sql.py`, `acb_skills/crm_tools.py`,
`tests/unit/test_crm_map_suggest_r8.py`, a new
`tests/unit/test_crm_overlay_read_r8.py` and `tests/unit/test_crm_agent.py`.
Gate: AGENT-SAFE. Size: M. Migration: none. Narrow reviewer: tenancy, for the
overlay read.

**CRM-Q20-3b · The overlaid board.** Done when:

1. `GET /crm/modules/{module}/board?slot=<slot>` returns the lanes in the
   lane order. Each lane has its value, its type and its count. The type is
   `open`, `won`, `lost` or `unsorted`. A lane also has the sum of `@amount`
   when the catalogue has one. One grouped statement through `field_sql.py`
   gives the counts.
2. Each lane holds its first 50 cards by `ext_modified_at`, in the row shape
   of the module list. The lane counts add up to the records of the module
   under the filters.
3. With a `stage` item, the rail row of the slot opens the module. It has
   the list or board switch of Deals. No card drags in Mirror mode.
4. `orderLanes` gains the type `unsorted`, last in both modes. The
   "Unsorted" lane shows while it holds a record, whatever the choice of
   "Empty stages".
5. The `visual-review` skill runs in light mode, at compact density, with a
   changed accent, and at phone width.

Files: `routes/crm/modules.py`, `routes/crm/field_sql.py`,
`routes/crm/overlay.py`, `ModuleList.tsx`, `KanbanBoard.tsx`,
`lib/board.ts`, `CrmRail.tsx`, `boardStages.test.ts`, `crmQ20.test.ts`, and
a new `tests/unit/test_crm_overlay_board_r8.py`. Gate: AGENT-SAFE. Size: M.
Migration: none.

#### 18.13.7 The cost for DEWiN (estimated)

| Run | Questions | Requests | Estimated input tokens |
|---|---|---|---|
| Purposes, first setup | 9: Operator_Associates, Operators, Asserts, Airwave, POCs, Circles, Branches, Company, and Contacts ("Existing Sites") | 1 | About 2,700 |
| Key fields, first setup | About 16, for Invoices, Payment_Received, Payment_Made, Bills, Outstanding and Operator_Associates | 6 | About 10,800 |
| Re-asks | About 6 | About 3 | About 1,800 |
| **First setup in `on`** | **About 31** | **About 10** | **About 15,300** |
| Shadow | 6: 4 purposes and 2 key fields | 2 | About 2,500 |
| A run on the same schema | 0 | 0 | 0 |

- Code answers the purpose of 9 of the 17 modules, and of Leads. It answers
  the name, the owner and the links of each module, and 6 key fields of the
  money modules.
- At the rate of §18.9.4, the first setup costs about USD 0.001 in the org's
  credits. The first setup of CRM-Q20-1 adds about 3 requests. Together they
  fit the day limit of 40 requests.
- A question in chat makes no decide call. "Revenue this quarter" costs 2
  tool calls. The answer of `crm_list_modules` grows from about 250 to about
  1,000 tokens.
- The measured count needs the post-flip check of CRM-Q31-3.

#### 18.13.8 Open owner calls

1. **May the catalogue apply with no approval?** It changes no record and no
   screen. Recommended: yes, with the admin screen of CRM-Q31-4 to change it.
   Nothing waits on this answer before the flip, because `shadow` writes
   nothing. The owner answers it with the flip of `crm.map_catalogue` to
   `on`, after CRM-Q31-4 ships.
2. **What does "revenue" mean by default?** Billed (the `invoice` modules) or
   received (the `payment_in` modules). Recommended: billed. DEWiN's invoices
   are whole, with 30,177 records and one date, and Payment_Received has no
   single amount. Each answer names its basis and offers the other number.
   ⚠️ 2026-10-17: CRM-Q32 makes it a question of each org, with Billed as
   the product default until the org answers (§18.14.11, call 1).
3. **Does rule 2 of the kinds gain `amount`, the owner and the parent?**
   This is the open call of CRM-Q20-1. Recommended: no, for reads. The overlay
   reads them from the catalogue (CRM-Q31), because a read moves no record.
   Rule 2 grows with CRM-Q21, where a value must land in a column.
4. **Which goes first?** Recommended: CRM-Q31-1 and CRM-Q31-2, because they
   serve DEWiN at once. CRM-Q20-3 serves no org until an org approves a role.

#### 18.13.9 Verification

- `bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"`
- `uv run pytest tests/unit/test_crm_catalogue.py tests/unit/test_crm_catalogue_r8.py tests/unit/test_crm_catalogue_put_r8.py tests/unit/test_crm_aggregate.py tests/unit/test_crm_aggregate_fields_r8.py tests/unit/test_crm_aggregate_r8.py tests/unit/test_crm_agent.py tests/unit/test_tool_schema_diet.py -q`,
  with no test skipped.
- `uv run pytest tests/unit/test_crm_map_pipeline.py tests/unit/test_crm_map_pipeline_r8.py tests/unit/test_crm_map_plan_r8.py tests/unit/test_crm_map_suggest_r8.py tests/unit/test_crm_overlay_read_r8.py tests/unit/test_crm_overlay_board_r8.py -q`,
  with no test skipped. Each slice runs the suites that exist when it ships.
- `uv run pytest tests/unit/test_email_decide_shadow.py tests/unit/test_email_decide_questions.py tests/unit/test_feed_decide.py tests/unit/test_crm_note_labels.py -q`.
  The other features of the registry must behave as before.
- `uv run python -m evals.crm_mapping --scripted`
- `npx tsc --noEmit && npx vitest run src/app/crm` in `workbench/control_plane`,
  for CRM-Q31-4 and CRM-Q20-3b.
- `uv run python scripts/affected_tests.py --run`

**The DB gate.** Each new R8 suite sets `pytestmark = _DB_GATE`, as
`test_crm_map_suggest_r8.py:71` does: `test_crm_catalogue_r8.py`,
`test_crm_catalogue_put_r8.py`, `test_crm_overlay_read_r8.py` and
`test_crm_overlay_board_r8.py`. Without it, `deploy.yml` has no ladder
database and the suite errors.

**The files that two slices share.** A slice that merges second takes the
change of the first, and runs the verification of both again.

| File | Slices |
|---|---|
| `crm_sync/catalogue.py` | CRM-Q31-1, CRM-Q31-2, CRM-Q31-3 |
| `routes/crm/field_sql.py` | CRM-Q31-2, CRM-Q20-3a, CRM-Q20-3b |
| `routes/crm/aggregate.py` | CRM-Q31-2, CRM-Q20-3a |
| `acb_skills/crm_tools.py` | CRM-Q31-1, CRM-Q31-2, CRM-Q20-3a |
| `routes/crm/catalogue.py` | CRM-Q31-1, CRM-Q31-2 (`entry_of`), CRM-Q31-4 |
| `routes/crm/mapping_plans.py` | CRM-Q31-3 |
| `routes/crm/overlay.py` | CRM-Q20-3a, CRM-Q20-3b |

### 18.14 Open questions (CRM-Q32, 2026-10-17)

**Status (2026-10-18).** CRM-Q32-1 to CRM-Q32-6 were built on
`crm-batch-q32` and merged as #1130, dark behind `CRM_QUESTIONS_ORGS`.
CRM-Q32-8 (the chat asks before it answers) is built 2026-10-18 on
`crm-q32-8`, not merged. CRM-Q32-9b (the picker of a sum) is specified
2026-10-18, not built. CRM-Q32-9a (the backend of a sum) is built 2026-10-18
on `crm-q32-9a`, not merged. The
spec audit gave CRM-Q32-8 NO-GO and CRM-Q32-9 GO-NARROWED, and its edits
are in. A second owner direction of 2026-10-18 widens CRM-Q32-8 to each
member with CRM access: an admin answers, and each other member proposes. They are verified
against code at `origin/main` `9e8a03e0e`. The backend came first.
Then CRM-Q32-3 built the screens, and the frontend half of CRM-Q32-4 built the
"Needs you" item of Sync health. CRM-Q32-7 is not built, because it waits for
a writer of a system page (WS-61). Specified 2026-10-17, and verified
against code at `origin/main` `c972551cb`, with CRM-Q31-1 to CRM-Q31-3 and
CRM-Q20-3a merged as #1122, dark. CRM-Q32 absorbs CRM-Q31-4: a correction of the catalogue is
the same act as an answer to a question. No slice needs a migration.

**Bottom line.** The CRM shows the admin each question that Jev could not
answer with confidence about the data of the org. Each answer becomes a
fixed fact. The catalogue, the totals, the mapping and the chat then use it,
and the AI never asks it again. CRM-Q32 makes no model call of its own.

**Owner direction (2026-10-17, in chat).** The mapping must be correct.
When the AI has a doubt about what to map and how, the CRM asks the user
first. The questions show somewhere in the CRM, as open items that the user
answers. The AI then knows how Metorite must organise, read and understand
the data.

**Owner direction, second part (2026-10-17, in chat).** It must scale. The
memory of the CRM about an org stays in one central place, so each user can
query it. It can become a part of the memory of the AI insights, for other
apps too. Do not build a store again if one exists. §18.14.4 answers it.

#### 18.14.1 What the code does today

Frontend paths in §18.14 are relative to `workbench/control_plane/src/app/crm/`.
Gateway paths are relative to `apps/services/gateway/gateway/`.

| Fact | Anchor |
|---|---|
| An unsure answer is under `SURE` (0.75), or its top two are closer than `MARGIN` (0.15). It goes once more with samples | `crm_sync/map_pipeline.py:137-138`, `map_pipeline.py:761-779` |
| An unsure purpose or key part closes as `null` ("asked, not sure"). The ranked candidates of the answer are not kept | `map_pipeline.py:1626-1632`, `map_pipeline.py:1705-1709` |
| An unsure role makes no suggestion (§18.9.4, rule 7). Its candidates are not kept either | `map_pipeline.py:992-1031` |
| An entry names each part that waits for a question in `open`. A part with `null` was asked. A part whose field is gone is in `stale` | `crm_sync/catalogue.py:192-215`, `catalogue.py:547-587` |
| The candidates of a key part come from code: the right type, a fill above 0, the most filled first, at most 40 | `map_pipeline.py:1519-1530` |
| `merge_item` keeps a part with `by: admin`. It cannot remove a part | `catalogue.py:456-477` |
| `apply_catalogue` writes catalogue items with no approval, under the plan lock, and changes no field rule | `routes/crm/mapping_plans.py:916-953` |
| `write_draft` puts items into the open draft. `commit` is the one approve | `mapping_plans.py:870-913`, `mapping_plans.py:628-660` |
| A suggestion approves the items of one slot from the draft, with a preview. Dismiss records the slot and module with the schema hash in the cursor row `zoho:map_dismissed` | `routes/crm/suggestions.py:270-300`, `suggestions.py:342-368`, `map_pipeline.py:578-623` |
| `GET /crm/catalogue` serves each member. `entry_of` is the one reader of one entry | `routes/crm/catalogue.py:304-345` |
| `CRM_CATALOGUE_ORGS` gates the catalogue | `routes/crm/flags.py:200-211` |
| The settings sections are one list. Suggestions and Sync health are admin sections in Mirror mode | `lib/settingsSections.ts:48-66`, `settingsSections.ts:92-100` |
| The rail draws each row with `RailRow`. Its `meta` is a muted count. No row has an attention badge today | `components/CrmRail.tsx:219-295`, `src/components/ui/RailRow.tsx:141-142`, `RailRow.tsx:336-340` |
| "Needs you" in Sync health is derived on the client from `GET /crm/sync/health`. It knows three kinds | `lib/syncHealth.ts:377-457`, `components/SyncHealthCard.tsx:61-65`, `SyncHealthCard.tsx:144-185` |
| My Day has four CRM kinds. `feed_rank.BASE` is the one table of kinds, and `base()` refuses an unknown kind. No kind has a once-a-day rule | `routes/shell/feed.py:695-696`, `feed.py:846`, `routes/shell/feed_rank.py:58-87`, `feed_rank.py:119`, `feed_rank.py:184-209` |
| `_short_note` adds one line to a CRM tool answer, and adds nothing when its read fails. No CRM tool returns a link today | `packages/acb_skills/acb_skills/crm_tools.py:386-406` |
| `crm_href` links one CRM record only. `crm_reports_href` links Reports. No builder links a settings section | `retrieval/sources.py:207-221` |
| The run assembly reads `GET /crm/mode` as the member | `apps/services/orchestrator/orchestrator/_tool_injection.py:1456-1490` |
| The shared question card of chat is `ElicitationCard`. The tool is `ask_questions` | `workbench/control_plane/src/components/ElicitationCard.tsx:119-268`, `packages/acb_skills/acb_skills/ask_tools.py:193-292` |

#### 18.14.2 Scope and non-goals

**In scope.**

1. One derived read of the open questions of an org, with the choices of
   each question.
2. An answer, a dismissal, a batch of best guesses, and Undo. An answer
   writes through the one plan seam. A dismissal writes a cursor row.
3. The corrections of CRM-Q31-4: the admin changes any part of the
   catalogue, also a part that code answered.
4. Five places that show the questions: CRM settings, the rail, Sync health,
   My Day and the chat.
5. The org-facts read seam, its CRM provider and its agent tool (§18.14.4).
6. The meaning of "revenue" as a question of each org.

**Not in scope.**

- A new model call. CRM-Q32 shows what the pipeline and code already know.
- A question to a member who is not a CRM admin.
- A second store of CRM facts. The plan holds them (§18.14.4).
- Native mode. Code answers each part of a Native CRM.
- The detection of a Zoho change. CRM-Q22 keeps it (the next paragraph).
- A write to Zoho.

**CRM-Q22 and CRM-Q32.** CRM-Q22 item 1 finds a change in Zoho. CRM-Q32
owns the one place where the admin answers. So a change reaches the admin
as a question of a kind below, and never as a second inbox.

- A new module with records becomes a `purpose` question when code cannot
  name its purpose. The derived read sees it with no work of CRM-Q22.
- A new value of a mapped stage field becomes a `stage_value` question. The
  derived read sees it too.
- A field that an answer named and that is gone, or has another type, makes
  the part `stale`. It becomes a `key_field` question again.
- A new field alone is no question. It "changes nothing" (§18.9.4).
- A field rule that fails stays a suggestion of CRM-Q22.

#### 18.14.3 The question model

**One derived read. No new table.** `crm_sync/questions.py` builds the
questions as pure functions from what the org holds today. The inputs are
the catalogue entries (`catalogue.build`), the approved plan, the open draft,
the cursor rows of the pipeline, and the empty slots. Two small states need
rows of their own. Both are cursor rows of `crm_sync_cursors`, which is
tenant-scoped with FORCE RLS, as `zoho:map_dismissed` is.

| Cursor row | Holds | Written by |
|---|---|---|
| `zoho:questions` | `dismissed`: the id of each question that the admin marked "Not relevant", with its schema hash. `seen`: the ids of the open set after the last run, and `new_at` | The dismiss route, and the sync scheduler after the mapping run |
| `zoho:map_pipeline` (exists) | Gains `doubts`: the slot of each unsure role, with its candidate modules, best first. `doubts` is a field of `Cache`, so `Cache.of` and `Cache.state` both carry it | The pipeline |

**The kinds.**

| Kind | Id | Shows when | Choices | Applies |
|---|---|---|---|---|
| `purpose` | `purpose:<Module>` | `purpose` is in `open` and the AI will not answer it (the gate below), or it is `null` by `ai`, or it is in `stale` | Up to 3 purposes, Jev's best first, then "Pick another" with the whole list of `PURPOSES` | At once, through `apply_catalogue` |
| `key_field` | `key:<Module>:<part>` | The same rule, for `amount`, `date`, `status` or `parent` of a money entry | Up to 3 fields, Jev's best first, each with its fill and 3 masked sample values. Then "None of these" and "Pick another field" | At once, through `apply_catalogue` |
| `slot` | `slot:<slot>` | A core slot is empty (`map_pipeline.slot_empty`), has no approved role, has no open suggestion, and has at least one candidate module | Up to 3 modules, each with its record count and 3 masked record names. Then "None of these" | Through the approve path of CRM-Q20-2, after a preview |
| `stage_value` | `stage:<slot>:<hash of the value>` | An approved `stage` item has no entry for a value that at least one record holds | Open, Won, Lost | Through `commit`, after a preview |
| `revenue` | `revenue` | The catalogue holds an `invoice` entry and a `payment_in` entry, each with records, and no admin answered | Billed (the `invoice` modules), Collected (the `payment_in` modules) | At once, through `apply_catalogue` |

**The gate of `open`.** A part in `open` waits for the AI or for the admin.
The admin sees it only when the AI will not answer it:

1. the mode of `crm.map_catalogue` for the org is `off` or `shadow`, or
2. the cache key of the part is parked (`Cache.parked`, `map_pipeline.py:543`).

In `on`, the admin sees a part only after the pipeline closed it as `null`.
So the admin never answers a question that the AI answers an hour later.

**The candidates, best first.**

- **Jev's order.** In `on`, the pipeline keeps the order of each unsure
  answer. A catalogue item gains `ranked`: each part closed as `null`, with
  up to 3 field keys or purpose words, by probability. The pipeline reads
  the rank from the re-ask answer when there is one, else from the first
  answer. No number is kept, and no number shows (CRM-Q31-4 item 2). The
  ranks come from answers that the org paid for already, so they cost
  nothing.
- **The doubts of the roles.** `doubts` is a field of `Cache`, beside
  `schema`, `items` and `failures`. `Cache.of` reads it and `Cache.state`
  writes it. The run writes `zoho:map_pipeline` whole
  (`map_pipeline.py:2375-2377`), so a field outside `Cache` would be lost.
  A cache hit on `SLOTS_KEY` keeps the doubts of that key.
- **Code's order.** With no rank, the order of `part_candidates` serves: the
  most filled first. A purpose question with no rank offers no short list,
  only "Pick another".
- **The candidates of a slot.** Each slot word maps to its slug of
  `catalogue.CORE_FITS`: `company` to `organizations`, `contact` to
  `contacts`, `lead` to `leads` and `deal` to `deals`. With no doubt, the
  slot takes each module whose purpose is in the fits of that slug and that
  holds records, the most records first. A module that the admin dismissed
  for that slot on the schema of today drops out (`map_pipeline.is_dismissed`).
- **The values of a stage.** One grouped statement through `field_sql.py`
  reads the distinct values of the stage field of an approved `stage` item,
  each with its count of records. It orders them by count and stops at
  `map_pipeline.DISTINCT_LIMIT` (500). Each value with no entry in `values`
  is one `stage_value` question.
- **A candidate that is gone** drops out. A question with no candidate left
  shows "Pick another field" only.

**The masked samples.** The read takes the 200 records with the lowest ids,
as `_MODULE_SAMPLE_SQL` does (`map_pipeline.py:1917-1920`). It shows 3 values of each
candidate through `map_pipeline.masked`, so a person's email, phone or name
shows as its pattern class. Only an admin reads them.

**Why it matters.** Code writes one sentence for each question from fixed
templates, with no model. The sentence names what the answer changes.

| Kind | The sentence names |
|---|---|
| `purpose` | The module, and that totals and chat answers about it wait for the answer |
| `key_field` `amount` | "Totals of <label> use this field." It also names revenue when the module is the basis of revenue |
| `key_field` `date` | "Totals of <label> by month or quarter use this date" |
| `key_field` `status` | "Counts of <label> by status use this field" |
| `key_field` `parent` | "Totals of <label> by customer use this link" |
| `slot` | "<Slot> holds no records. <Module> could stand in for it" |
| `stage_value` | "<Count> records with this value show as Unsorted" |
| `revenue` | "Each answer about revenue uses this. Until you answer, Metorite uses Billed" |

**The wire.** `GET /crm/questions` returns `{"open": n, "shown": [...],
"more": m}`. Each question has this shape:

```json
{"id": "key:Payment_Received:amount", "kind": "key_field",
 "module": "Payment_Received", "label": "Collection", "part": "amount",
 "reason": "unsure", "records": 8681, "money": true,
 "why": "Totals of Collection use this field.",
 "choices": [{"value": "IP_Amount", "label": "IP Amount", "fill": 0.52,
              "samples": ["12400", "8000", "3250"], "best": true}],
 "none": true, "other": true, "current": null}
```

- `reason` is `open` (the AI will not ask), `unsure` (the AI asked and was
  not sure) or `stale` (the field of an answer is gone).
- `current` is the answer in use, for a correction. It is `null` for an open
  question.
- A `slot` question has no `fill`. A `stage_value` question has `count`.

**Who may read and answer.** The guards of the Field map: the CRM switch,
`CRM_MIRROR` (else 404), `admin:access:manage` (else 403) and Mirror mode
(else 409 `not_mirror`). The new list `CRM_QUESTIONS_ORGS` holds the orgs
that get the questions. `flags.questions_allowed(org)` is
`catalogue_allowed(org)` AND a place on `CRM_QUESTIONS_ORGS`. An org outside
gets 404 `questions_off`. The list ships empty, and `*` means every org. The
org comes from the session (R5).

#### 18.14.4 Org facts: one seam, no second store

**The decision (2026-10-17, from the survey of the stores of the org).**
The answered facts of the CRM stay in the mapping plan. Every app reads the
facts of the org through ONE read seam, `org facts`. No ticket of CRM-Q32
adds a table.

**What the survey found.**

| Store | Fit for org facts | Why |
|---|---|---|
| The mapping plan (`crm_mapping_plans`) | **Yes, for the CRM.** It is the store | It is per org, with FORCE RLS. It has versions, one lock, one Undo, and `by` for each part (`code`, `ai`, `role`, `admin`) |
| Mem0 `org:global` | **No** | One key serves the whole deployment. Its table has no `organization_id` and no RLS. Retrieval is fuzzy and a model extracts the text. D17 plans the tenant binding and is not built. Production runs with `MEM0_ENABLED=false` and the table does not exist (`packages/acb_memory/acb_memory/compartments.py:35-38`, `compartments.py:160-183`) |
| Knowledge (WS-61, `knowledge_base.md`) | **Yes, for people to read and cite** | Its tables have `organization_id` and FORCE RLS (migration 272), grants and versions. It holds no structured fact, and it is dark behind `KNOWLEDGE_ENABLED`, `KNOWLEDGE_ORGS` and `COMPANY_SEARCH_ENABLED` |
| `org_settings` (`acb_common/org_settings.py`) | No | It holds the branding only, and no prompt reads it |
| A data dictionary or a semantic layer | Does not exist | |

**1. The CRM facts stay in the plan.** An answer writes through
`apply_catalogue` or through the approve path (§18.14.6). The meaning of
revenue is one org-level item of the kind `catalogue` in the same plan:

```json
{"kind": "catalogue", "module": "@org", "revenue": "invoice",
 "by": {"revenue": "admin"}}
```

- A Zoho API name cannot start with `@`, so `@org` never names a module.
- `revenue` takes `invoice` (billed) or `payment_in` (collected).
- Rule 4 of the kinds (`catalogue.item_problem`) learns `@org` and its one
  part. `kind_key` gives `("catalogue", "@org")`. `catalogue.build` never
  makes an entry of it.

**2. One read seam for every app.** A new `gateway/org_facts.py` holds a
small registry. Each app registers a provider. A provider returns the facts
of its app as rows of one shape:

| Column | Example |
|---|---|
| `app` | `crm` |
| `subject` | `module:Invoices`, `field:Invoices.Total_Product_Amount`, `term:revenue` |
| `key` | `amount` |
| `value` | `Total_Product_Amount` |
| `meaning` | "The amount of an invoice is Total Product Amount." |
| `source` | `code`, `ai` or `admin` |
| `set_at` | The time of the plan version that holds the part |
| `set_by` | `admin`, `Metorite` or `Jev`. Never an email, because an agent reads it |

- **The CRM provider** reads the catalogue (`catalogue.build` through
  `routes/crm/catalogue._load`) and the approved plan items. It returns the
  purpose and each key part of each entry, each approved role, target and
  stage, and the meaning of revenue. A part that the admin left as "none"
  is a fact too: "Collection has no single amount."
- **Other apps** (email, projects) add a provider later. The registry needs
  no change for them.
- **The read route** `GET /org/facts?app=&q=` lives in a new
  `routes/org_facts.py`. The org comes from the server (R5). `q` matches
  the subject and the meaning, case-insensitive, in code. Any member may
  read. The CRM provider calls `access.require_crm_access(user)`
  (`routes/crm/access.py:98`). A member that the CRM admits reads the CRM
  facts, and any other member gets none.
- **The owner of the seam.** WS-53 owns `org facts` until a cross-app owner
  exists. `work_plan.md` §4 records it.
- **The agent tool** `org_facts(app, query)` loads with the `crm` tool
  family only, for now (coordinator decision, 2026-10-17). So the core floor
  does not change: `CORE_SCHEMA_TOTAL_CEILING` is 6,700, and the measured
  total is 6,680 (`test_tool_schema_diet.py:256`). The tool reads the route
  as the member.
- **Follow-up.** A later slice makes `org_facts` a core tool, after WS-23
  pays for it by a cut of another core tool. §18.14.13 records it.
- **The CRM facts block.** A run whose agents hold a CRM tool gets one
  compact block. It lists the answered facts of the money modules and of the
  stages, at most 12 lines. It goes in at the run assembly, beside the read
  of `GET /crm/mode` (`_tool_injection.py:1456-1490`). This amends
  "How the catalogue reaches the model" of §18.13.4 for answered facts
  only. The rest of the catalogue stays in `crm_list_modules`.
  *(Amended 2026-10-19, WS-47 parity.)* The block holds 13 lines at most.
  Its second line, `CRM_ROUTING_LINE`, sends business figures (billing,
  invoices, collections, payments, circles, sites, revenue and amounts) to
  the CRM tools. It says that `search_company` finds documents, not CRM
  records. The facts keep their 11 lines.

**3. People see the facts in Knowledge.** When Knowledge is on for the org,
the CRM writes one read-only page, "How our CRM data is organised", in the
`company` space. The system writes it, not an agent proposal. The CRM builds
it from the org-facts read after each answer. `search_company` and people
then find and cite it.

When Knowledge is off, the CRM writes nothing. Knowledge has no writer for a
system page today, so this is a later slice (CRM-Q32-7).

**4. Onboarding scales.** A new org starts with the facts of code only, at
0 tokens. Jev then fills each sure fact. The open questions fill the rest.
No org needs a setup by hand.

**5. Mem0 `org:global` is not a store of org facts** until D17 ships. One
key serves every org there, with no RLS, so a fact of one org could reach
another org. §18.14.13 records the risk.

#### 18.14.5 Where it shows

**In CRM settings, as a section beside Suggestions.** Recommended over a
rail view, for one reason. `SETTINGS_SECTIONS` is the one list of admin
places, with the admin and Mirror gates that a question needs. A rail view
would be a second nav entry, and it would show to members who cannot
answer.

- `lib/settingsSections.ts` gains `{ id: "questions", label: "Open
  questions", icon: "CircleHelp", audience: "admin", modes: ["mirror"] }`,
  before Suggestions. The client learns `CRM_QUESTIONS_ORGS` from the
  answer of `GET /crm/questions`. A 404 `questions_off` sets a new field of
  the section context, and `visibleSections` then hides the section.
- When the open count is above 0, `defaultSection` opens it first.

**A count on the rail.** The row "CRM settings" and the section row "Open
questions" show the open count. The count shows to an admin only, and hides
at 0.

The rows use the `meta` of `RailRow`. A count of an attention item needs a
tone that `meta` does not have. So `src/components/ui/RailRow.tsx` gains one
prop, `metaTone: "muted" | "attention"`. It is the one rail primitive
(DESIGN_SYSTEM.md §6b), so the CRM adds no local badge.

- `attention` draws the count in the token `--primary`, the tone of the
  `primary` `Badge`. No new token.
- A count with `attention` stays visible on hover. The `actions` of the row
  take only the place of a `muted` count (`RailRow.tsx:283`).
- The same PR adds `metaTone` to DESIGN_SYSTEM.md §6b.

**A block in Sync health "Needs you".** `needsYou` (`lib/syncHealth.ts:418`)
gains the kind `questions`. It gives one item, "<n> open questions about
your data", with the action `answer`. The action opens the section.
`GET /crm/sync/health` gains `open_questions`, so `needsYou` stays pure.

**Where the count comes from.** The count is the length of `seen` in the cursor row `zoho:questions`, so a
poll builds no question. The questions step writes `seen` after each sync
run. Each answer, dismissal, Undo of a dismissal and batch writes it again
in its own transaction, so the count agrees with the rail at once. It is
`null` before the first step (follow-up of 2026-10-18).

**A card on My Day for the CRM admin.** A new kind
`crm_open_questions` joins `CRM_KINDS` (`routes/shell/feed.py:695`) and
`feed_rank.BASE`, with the base 22, below `digest_ready` (24).

- **A questions step after each sync run.** The scheduler runs it after
  each sync run, for an org where `questions_allowed` is true. The mapping
  modes do not gate it, because each of them is `off` by default. The step
  builds the open ids and compares them with `seen` of `zoho:questions`. It
  writes `seen`, `new_at` and `money` (true while a money question is open).
- **One card a day at most.** The step sets `new_at` only when an id is new.
  The card shows while `new_at` is less than 24 hours old. Its signal id is
  `crm:questions:<UTC date of new_at>`, so a second card on the same day is
  the same card.
- **My Day reads one cursor row.** `aggregate.my_day_rows` reads only
  `zoho:questions`, inside its one session. It builds no question.
- **No nag.** An answer that only closes questions sets no `new_at`. The
  fatigue of `feed_rank` applies, and a member can mute the kind.
- **Group.** `needs_you` while `money` is true, else `fyi`.
- **Who.** Only a member with `admin:access:manage` and the CRM access rule
  gets it. `aggregate.my_day_rows` adds `questions` for an admin only.
- **Act.** "Answer", to a new `crm_settings_href(section)` beside
  `crm_reports_href` (`retrieval/sources.py:218`). `crm_href` links records
  only. The label in `src/lib/shell/feed.ts` `FEED_KIND_LABELS` is "Open
  questions".
- **The kind tables of My Day.** The five kind tables of
  `specs/my_day_feed.md` name `crm_open_questions` since 2026-10-17: the
  groups (§5), the CRM kinds (§5.5), the bases, the groups of the rank, and
  the state facts.

**One line in the chat.** When an answer of a CRM tool depends on an open
question, the tool adds one line. It never blocks, never asks in the chat,
and uses the stated default. ⚠️ CRM-Q32-8 amends this (owner direction,
2026-10-18). The chat tells each member with CRM access what is not clear,
and asks first, as a card. An admin answers, and each other member proposes.

- `crm_list_modules` writes "open question" on a part of an entry. An
  example is "Amount: an open question." The money block names the basis of
  revenue as "Billed (the default until a CRM admin answers)".
- `crm_aggregate` on a key word with no key field gives 422 `no_key_field`
  today (CRM-Q31-2 item 3). When the part is an open question, the gateway
  puts `href` in the 422 detail, from `crm_settings_href("questions")`. The
  message adds: "A CRM admin can answer this in CRM settings, Open
  questions." `crm_tools` passes the `href` on, and does not import a link
  builder.
- **A revenue total** is `sum_amount` on a module whose purpose is `invoice`
  or `payment_in`, while `@org` has no admin answer. It adds one line: "This
  uses billed revenue, the default. A CRM admin can change it in Open
  questions."
- The line follows `_short_note` (`crm_tools.py:386-406`). A failed read of
  the questions adds no line.
- The line reads `GET /crm/catalogue`, which each member may read. The
  catalogue entry gains `questions`: the ids of its open parts, only while
  `questions_allowed` is true. `CatalogueResponse` gains `revenue`:
  `{value, by}` from the `@org` item. A member then learns that a question
  is open, and never its samples.

#### 18.14.6 Answering

**One click a question.** `POST /crm/questions/{id}/answer` with
`{"value": <choice>}` writes the answer.

| Kind | The click | The write | Undo |
|---|---|---|---|
| `purpose`, `key_field`, `revenue` | One choice | `apply_catalogue` with the part `by: admin`. It applies at once, because it changes no record and no screen (§18.13.4) | Sends `"@auto"` for a part that Metorite chose, or the earlier choice of the admin |
| `slot` | One module, then Approve in the panel | `write_draft` with the `role` item, by the admin. The panel of CRM-Q20-2 shows real records first. Approve calls `POST /crm/mapping/suggestions/{slot}/approve` | The Undo of CRM-Q20-2 (`POST .../{slot}/undo`) |
| `stage_value` | Open, Won or Lost. The card shows the count of records that move from Unsorted first | Under `lock_plan`: `commit` with the approved items and the `stage` item that gains the value, then `carry_draft`, as `approve_suggestion` does (`suggestions.py:283-293`). A plan that moved gives 409 `plan_moved` | Commits the `stage` item without the value, the same way |

A `slot` or a `stage_value` changes what records mean, so it always goes
through the approve path (§18.9.4).

**"None of these".** On a `key_field`, it stores `null` with `by: admin`:
no field holds the part. On a `purpose`, it stores `other` with `by: admin`.
On a `slot`, it records the question id in `zoho:questions` with
`slots_digest`. It does not call `map_pipeline.dismiss`, because that row
keeps one module for each slot.

**"Not relevant".** `POST /crm/questions/{id}/dismiss` records the id in
`zoho:questions` with the schema hash of the question. A changed schema
asks again. `revenue` takes no dismissal, because it has a default.

- The hash of a module question is `catalogue_hash` of the module
  (`map_pipeline.py:1504`).
- The hash of a slot is `slots_digest`.
- The hash of a stage value is the hash of the options of the stage field.

**The corrections of CRM-Q31-4.** `PUT /crm/catalogue/{module}` stays as
CRM-Q31-4 item 4 says: a field or a purpose word, `null`, or `"@auto"`. It
calls the same writer as the answer route. `GET /crm/questions?all=1` adds
each answered part as a question with `current`, so the admin changes any
part in the same card. One writer serves both doors.

- **The gate of the PUT.** `PUT /crm/catalogue/{module}` needs
  `questions_allowed`, else 404 `questions_off`. It has the guards of the
  Field map too.
- **`"@auto"` puts back the answer of the pipeline.** `merge_item` cannot
  remove a part, so `apply_catalogue` gains the keyword `clear`. For each
  part, it reads the cached item of the pipeline in `zoho:map_pipeline`
  `items`: `catalogue:purpose:<Module>` for a purpose, and
  `catalogue:<Module>` for a key part. It puts that part back with
  `by: ai` and its `ranked`. It removes the part only when the cache holds
  none.
- **Why.** In `on`, a cache hit (`map_pipeline.py:1756-1759`) keeps the
  cached item in `working`, never in `fresh`. So the pipeline never writes
  it again. A plain removal would leave the part empty, with no question.

**Batch: accept Jev's best guesses.** `POST /crm/questions/accept-best`
with `{"ids": [...], "dry_run": true}` returns each question, its best
guess, and the sentence of what changes. The admin reads it in a Modal.
The same call with `"dry_run": false` applies them.

- Only `purpose` and `key_field` questions with a rank from Jev join. A
  `slot` or `stage_value` changes what records mean, so it never joins a
  batch. `revenue` never joins, because it has a default.
- It writes ONE `apply_catalogue` call, so one plan version. Its Undo sends
  `"@auto"` for each part of the batch.

**Errors.** A choice that is not in the choices, or a field of the wrong
type, gives 422 `bad_answer`. A question that is no longer open gives 409
`question_moved`, and the card reads the list again. A plan that moved
gives 409 `plan_moved`, as today.

#### 18.14.7 Order and caps

`questions.rank` orders the open questions by impact, in this order:

1. `revenue`, because each answer about money uses it.
2. Each question of a money entry (`MONEY_PURPOSES`) or of the slot
   `deal`, the most records first. Inside a module: `amount`, `date`,
   `status` and `parent`.
3. Each `purpose` question, the most records first. A purpose decides
   whether the key parts get asked.
4. Each other question, the most records first.

The section shows 5 questions, then "Show <m> more". The rail and Sync
health show the whole count. On DEWiN with the catalogue `off`, the read
gives about 9 purpose questions and the key parts of 6 money modules
(§18.13.7). So the first 5 are revenue, then the amount and the date of
Invoices and of Collection.

#### 18.14.8 The AI side and the cost

- **An admin answer always wins.** `merge_item` keeps a part with
  `by: admin`, so the pipeline never replaces it (§18.13.4). The read of the
  catalogue puts an admin part first.
- **No re-ask.** The pipeline builds no question of a part with `by: admin`.
  A part with `null` by `admin` is answered, and is never in `open`. A test
  proves both.
- **A dismissal holds** until the schema hash of the question changes.
- **The chat reads answered facts as fixed.** `crm_list_modules`, the key
  words of the aggregate and the org-facts block read the same plan. A part
  with `by: admin` shows with no "open question".
- **Cost: no decide call.** CRM-Q32 reads the answers that the pipeline
  paid for, and keeps their order in `ranked` and `doubts`. The read, the
  answer, the batch and the card call no model. The chat line costs 0 extra
  tool calls. The org-facts tool costs one schema in a run that loads the
  `crm` family. The CRM facts block costs at most 12 lines in a CRM run.

#### 18.14.9 The screens

Each screen follows `DESIGN_SYSTEM.md`. It uses the parts of
`src/components/ui/`, the shared components of `src/components/` and the
tokens only. `Tabs` is `src/components/Tabs.tsx` and `EmptyState` is
`src/components/EmptyState.tsx`. The `Card` frame of
`components/SettingsCards.tsx:34` holds each card.

**Open questions (the section).**

- The title is "Open questions". The note under it says "Jev was not sure
  about these. Your answer becomes a fixed fact for totals and chat."
- A row of `Tabs` (segmented): "Open (<n>)" and "Your answers".
- One card for each question. The top line is the label of the module and
  the part, for example "Collection: amount". A `Badge` names the reason:
  "Not sure" (warning), "Field gone" (warning) or "Not asked" (neutral).
- Under it is the sentence of why it matters, in muted text.
- Each choice is one `Button` `variant="ghost"`. It shows the field label,
  the fill ("52% filled") and the 3 samples in muted mono text. Jev's best
  choice carries `RecommendedBadge` (`src/components/RecommendedBadge.tsx:24-35`)
  as it is, with its label "Recommended". It takes no props, so its fences
  (`genUITemplates.test.ts`, `elicitationCard.test.ts`) do not change.
- "None of these" is a ghost `Button`. "Pick another field" opens a
  `SelectButton` of each field of the right type. "Not relevant" is a ghost
  `Button` at the end of the card.
- A click applies, and a `useToast` toast says "Saved. Totals of Collection
  now use IP Amount." with the action Undo.
- A `slot` card says "Preview <Module> as <Slot>". It opens the
  `SuggestionPanel` of `components/Suggestions.tsx:270`.
- A `stage_value` card shows the value, its count, and three ghost Buttons:
  Open, Won and Lost.
- The `revenue` card shows two choices with the module names under each,
  and the line "Until you answer, Metorite uses Billed."
- After 5 cards: a ghost Button "Show <m> more".
- Above the cards, when 2 or more questions have a best guess: a secondary
  Button "Accept Jev's best guesses (<k>)". It opens a `Modal` with one line
  for each question ("Collection: amount, IP Amount") and the buttons
  "Apply <k> answers" and "Cancel".
- **Empty.** `EmptyState`: "No open questions. Jev is sure about your data,
  or you answered each question."
- **Error.** "Could not load the questions. Try again." with a Button.

**Your answers (the corrections of CRM-Q31-4).** One row for each module.
It holds its purpose and its key parts, under the Zoho labels. A small text
says "You chose", "Metorite chose" or "Not set". Each part has a
`SelectButton` to change it, with "Let Metorite choose" for `"@auto"`. No
confidence number and no engine word shows.

**The rail.** The "CRM settings" row and the "Open questions" section row
show the count, with `metaTone="attention"`.

**Sync health.** One `<li>` in "Needs you", as the other kinds: a `Badge`
"Questions" (tone `primary`), the text, and a secondary Button "Answer".

**My Day.** The generic card of the feed, with "Open questions" as the kind
label and "Answer" as the act.

**Phone width (375 px).** A card stacks its choices one under the other.
The samples wrap under the label. The batch Modal is full width.

**The visual review.** The `visual-review` skill runs on the section, the
rail, Sync health and the batch Modal. It runs in light mode, at compact
density, with a changed accent, at 375 px, and beside the Suggestions
section.

#### 18.14.10 Tickets

| Ticket | Slice | Gate | Size | Waits for |
|---|---|---|---|---|
| CRM-Q32-1 | The question read: `crm_sync/questions.py`, `GET /crm/questions`, `ranked` and `doubts` | AGENT-SAFE | M | — |
| CRM-Q32-2 | Answer, dismiss, batch and the PUT of CRM-Q31-4 | AGENT-SAFE | M | CRM-Q32-1 |
| CRM-Q32-3 | The section, "Your answers", the rail count and the batch Modal | AGENT-SAFE | M | CRM-Q32-2 |
| CRM-Q32-4 | Sync health "Needs you" and the My Day card | AGENT-SAFE | S | CRM-Q32-3 |
| CRM-Q32-5 | The org-facts seam, the CRM provider, `GET /org/facts`, the tool (with the `crm` family) and the CRM facts block | AGENT-SAFE | M | CRM-Q32-2 |
| CRM-Q32-6 | The chat line | AGENT-SAFE | S | CRM-Q32-1 |
| CRM-Q32-7 | The Knowledge page "How our CRM data is organised". ⚠️ NOT dispatchable: a stub | AGENT-SAFE to build, later | S | CRM-Q32-5, and a writer of a system page that WS-61 specifies in `knowledge_base.md` |
| CRM-Q32-8 | The chat tells each member what is not clear and asks before it answers. An admin answers, and each other member proposes. `crm_answer_question` serves both (owner direction 2026-10-18, two parts). ✅ Built 2026-10-18 on `crm-q32-8`, not merged | AGENT-SAFE | L | #1133 (CRM-Q29 rounds 4 and 5), #1132 (merged), CRM-Q32-9a and `crm-questions-copy` |
| CRM-Q32-9a | The backend of an amount as the sum of 2 to 5 fields. ✅ Built 2026-10-18 on `crm-q32-9a`, not merged | AGENT-SAFE | M | This spec merged |
| CRM-Q32-9b | The picker of a sum, and "Your answers". ✅ Built 2026-10-18 on `crm-q32-9b`, not merged | AGENT-SAFE | S | CRM-Q32-9a and the branch `crm-questions-copy` |

**The flips.** A name in `CRM_QUESTIONS_ORGS` spends nothing, so it is the
grant `enforcement-flip`. The org needs `CRM_CATALOGUE_ORGS` too, which is
the same grant. CRM-Q32 adds no owner flip.

**Migrations.** None. Each state is a cursor row or a plan item. A slice
that finds a need takes the next free number at build time, and checks it
again at merge (R1).

**CRM-Q32-1 · The question read.** Done when:

1. A new `crm_sync/questions.py` holds the five kinds, the gate of `open`,
   `rank`, the ids and the sentences of why. Each is a pure function. It
   reads no database and calls no model. A unit test proves each kind on synthetic
   data with DEWiN's shape.
2. `GET /crm/questions` lives in a new `routes/crm/questions.py`. It has the
   guards of §18.14.3 and runs in one `_tenant_session()`. `all=1` adds the
   answered parts with `current`.
3. The body holds at most 3 samples for each choice, through
   `map_pipeline.masked`. A test seeds an email, a phone and a name. It
   proves that each reaches the body as its pattern class only.
4. `questions.count_open(db, org)` gives the count of a full read. Sync
   health and My Day read `seen` of `zoho:questions` instead. Each answer
   writes `seen` again (§18.14.5, follow-up of 2026-10-18).
5. The pipeline writes `ranked` on each catalogue part that it closes as
   `null`, from the re-ask answer when there is one. `merge_item` carries
   `ranked` and drops the rank of a part with `by: admin`. `item_problem`
   accepts `ranked` with at most 3 strings for each part.
6. `doubts` is a field of `Cache`. `Cache.of` and `Cache.state` carry it,
   and a cache hit on `SLOTS_KEY` keeps it. A test runs twice on one schema
   and proves that the doubts stay.
7. `item_problem`, `kind_key` and `merge_item` know the item `@org` with
   the part `revenue`. `catalogue.build` makes no entry of it.
8. The catalogue entry gains `questions`, the ids of its open parts, only
   while `questions_allowed` is true. `CatalogueResponse` gains `revenue`:
   `{value, by}` from the `@org` item. The body of `GET /crm/catalogue`
   stays free of record values.
9. In `on`, a part in `open` makes no question. In `off`, it does. A
   parked key makes one. A test proves the three.
10. `routes/crm/flags.py` gains `questions_allowed`: `catalogue_allowed`
    AND a place on `CRM_QUESTIONS_ORGS`. `acb_common/settings.py` gains
    `CRM_QUESTIONS_ORGS`. A unit test proves the AND in all four cases.
11. The `slot` and `stage_value` reads follow §18.14.3. A test proves that
    a module that the admin dismissed for a slot is no candidate.
12. R8: `test_crm_questions_r8.py` seeds two orgs with different modules,
    plans and cursor rows. Each org reads only its own questions. A member
    who is not an admin gets 403, and Native mode gets 409.
13. R8: the read answers under 1 s with 25 modules and 1,300 field
    definitions, and the test asserts it.

Files: a new `crm_sync/questions.py`, a new `routes/crm/questions.py`,
`routes/crm/__init__.py`, `routes/crm/flags.py`, `routes/crm/catalogue.py`,
`crm_sync/catalogue.py`, `crm_sync/map_pipeline.py`,
`acb_common/settings.py`, and the new tests `tests/unit/test_crm_questions.py`
and `tests/unit/test_crm_questions_r8.py`. Also `test_crm_catalogue.py` and
`test_crm_map_pipeline.py`. Gate: AGENT-SAFE. Size: M. Migration: none.
Fences: the two new suites, and `test_crm_map_pipeline.py` for `ranked`.

**CRM-Q32-2 · Answer, dismiss, batch and corrections.** Done when:

1. `POST /crm/questions/{id}/answer` writes each kind as the table of
   §18.14.6 says. A test proves each kind and each error.
2. `apply_catalogue` gains `clear`. `"@auto"` puts back the cached part of
   the pipeline with `by: ai` and its `ranked`, and removes the part only
   when the cache holds none. An R8 test proves both, in `on`.
3. `PUT /crm/catalogue/{module}` (CRM-Q31-4 items 3, 4 and 6) calls the same
   writer, behind `questions_allowed`. `test_crm_catalogue_put_r8.py`
   proves CRM-Q31-4 item 6, and 404 `questions_off`.
4. `POST /crm/questions/{id}/dismiss` writes `zoho:questions`. A changed
   schema hash shows the question again. A test proves both.
5. `POST /crm/questions/accept-best` with `dry_run` writes nothing. Without
   it, it writes one plan version, and only `purpose` and `key_field` join.
   A test sends a `slot` id and gets 422.
6. The pipeline asks no part with `by: admin`, also a part with `null` by
   `admin`. This is true today: `entry_of` keeps a stored part out of
   `open` (`catalogue.py:573-580`). A test with a scripted fake of `decide`
   proves 0 `ask` calls for it, and stays as a fence.
7. A `stage_value` answer holds `lock_plan`, commits through `commit` and
   calls `carry_draft`. It reports the count of the records that leave
   Unsorted. A plan that moved gives 409 `plan_moved`. Its Undo commits the
   item without the value.
8. "None of these" on a `slot` writes `zoho:questions` with `slots_digest`.
   A test proves that `zoho:map_dismissed` does not change.
9. R8: an admin of org B cannot answer or dismiss a question of org A.
10. The actor comes from `UserContext` only (R5, R11).

Files: `routes/crm/questions.py`, `routes/crm/catalogue.py`,
`routes/crm/mapping_plans.py`, `crm_sync/questions.py`,
`crm_sync/map_pipeline.py`, and the tests
`tests/unit/test_crm_questions_answer_r8.py`,
`tests/unit/test_crm_catalogue_put_r8.py` and `test_crm_map_pipeline.py`.
Gate: AGENT-SAFE. Size: M. Migration: none. Narrow reviewer: tenancy and
the plan lock.

**CRM-Q32-3 · The screens.** Done when:

1. `lib/settingsSections.ts` holds the section `questions`, gated as
   §18.14.5 says. A 404 `questions_off` on `GET /crm/questions` hides it.
   `components/crmQ32.test.ts` proves the gate.
2. The section, its cards and "Your answers" follow §18.14.9. The copy lives
   in a new `lib/questions.ts`, as `lib/suggestions.ts` holds its own.
3. `lib/api.ts` gains `listQuestions`, `answerQuestion`, `dismissQuestion`,
   `acceptBest` and `putCatalogue`. Each write calls `invalidate("crm:")`.
4. Each answer shows a toast with Undo. Undo sends the value of §18.14.6.
5. `RailRow` gains `metaTone`. `attention` draws in `--primary` and stays
   visible on hover. `src/components/ui/RailRow.test.ts` proves both tones
   and the hover. DESIGN_SYSTEM.md §6b names `metaTone` in the same PR. The
   CRM rail passes the count to the two rows.
6. The batch Modal lists the dry run and applies it.
7. `components/crmQ32.test.ts` covers the kinds, the empty state, the error
   state, the cap of 5 and the batch.
8. The `visual-review` skill runs as §18.14.9 says.

Files: `lib/settingsSections.ts`, a new `lib/questions.ts`, `lib/api.ts`, a
new `components/OpenQuestions.tsx`, `components/PipelineSettings.tsx`,
`components/CrmRail.tsx`, `page.tsx`, `src/components/ui/RailRow.tsx` and
`workbench/control_plane/DESIGN_SYSTEM.md`. The tests are
`components/crmQ32.test.ts` (new) and `src/components/ui/RailRow.test.ts`.
Gate: AGENT-SAFE. Size: M. Migration: none.

**CRM-Q32-4 · Sync health and My Day.** Done when:

1. `GET /crm/sync/health` gains `open_questions`. `needsYou` gives the
   kind `questions` with the action `answer`. `crmQ9.test.ts` proves it.
2. `crm_open_questions` joins `CRM_KINDS`, `feed_rank.BASE` (22) and the
   group rule of §18.14.5. `prefs` accepts it as a kind to mute.
3. A questions step runs after each sync run, gated by `questions_allowed`
   and not by the mapping modes. It writes `seen`, `new_at` and `money` in
   `zoho:questions`. It sets `new_at` only when an id is new. A test proves
   that an answer sets no `new_at`, and that the step runs with each mode
   `off`.
4. `aggregate.my_day_rows` reads only `zoho:questions`, in its one session.
   The card shows for an admin only, at most once a day. A test with two
   runs on one day proves one signal id.
5. `retrieval/sources.py` gains `crm_settings_href(section)` beside
   `crm_reports_href`. The card links through it.
6. `FEED_KIND_LABELS` gains "Open questions".
7. The five kind tables of `specs/my_day_feed.md` name `crm_open_questions`
   since 2026-10-17: the groups (§5), the CRM kinds (§5.5), the bases, the
   groups of the rank, and the state facts. The slice marks the §5.5 row
   BUILT.

Files: `routes/crm/sync.py`, `lib/syncHealth.ts`,
`components/SyncHealthCard.tsx`, `routes/shell/feed.py`,
`routes/shell/feed_rank.py`, `routes/crm/aggregate.py`,
`crm_sync/scheduler.py`, `retrieval/sources.py`, `src/lib/shell/feed.ts`
and `project-docs/specs/my_day_feed.md`. The tests are
`tests/unit/test_feed_rank.py`, `tests/unit/test_feed_crm_kinds.py`,
`tests/unit/test_feed_crm_kinds_r8.py`, `tests/unit/test_crm_questions_r8.py`
and `components/crmQ9.test.ts`. Gate: AGENT-SAFE. Size: S. Migration: none.

**CRM-Q32-5 · The org-facts seam.** Done when:

1. A new `gateway/org_facts.py` holds the registry, the row shape of
   §18.14.4 and `register(provider)`. A provider reads in the caller's
   tenant session.
2. The CRM provider returns the facts of §18.14.4 from the catalogue and
   the approved plan. It calls `access.require_crm_access(user)` first. It
   reads no record value and no email.
3. `GET /org/facts?app=&q=` lives in a new `routes/org_facts.py`. The org
   comes from the server. A member with no CRM access gets no CRM fact.
4. The tool `org_facts(app, query)` lives in a new
   `acb_skills/org_facts_tools.py`. It loads with the `crm` tool family
   only. `test_tool_schema_diet.py` pins its parameters, and the core total
   stays under `CORE_SCHEMA_TOTAL_CEILING` (6,700) with no edit.
5. The run assembly adds the CRM facts block, at most 12 lines. It adds it
   only when the run holds a CRM tool and the org is in `CRM_QUESTIONS_ORGS`.
6. R8: `test_org_facts_r8.py` seeds two orgs. Each reads only its own
   facts, through the route and the tool.
7. A fence proves that a run of org A never carries the CRM facts block of
   org B.
8. A structural test proves that no module outside `org_facts.py` and the
   providers builds a fact row.
9. `work_plan.md` §4 names WS-53 as the owner of the org-facts seam, until
   a cross-app owner exists.

Files: a new `gateway/org_facts.py`, a new `routes/org_facts.py`, the
gateway router list, a new `acb_skills/org_facts_tools.py`,
`acb_skills/skill_families.py` (the `crm` family) and `project-docs/work_plan.md`
§4. Also `apps/services/orchestrator/orchestrator/_tool_injection.py` and
`tests/unit/test_tool_schema_diet.py`. The new tests are
`tests/unit/test_org_facts.py` and `tests/unit/test_org_facts_r8.py`. Gate:
AGENT-SAFE. Size: M. Migration: none. Narrow reviewer: tenancy.

**CRM-Q32-6 · The chat line.** Done when:

1. `crm_list_modules` writes "an open question" on each open part. It names
   the basis of revenue in the money block, as §18.14.5 says.
2. The gateway puts `href` in the 422 detail of `no_key_field` when the
   part is an open question. `crm_aggregate` adds the line of §18.14.5 with
   that `href`, and imports no link builder.
2a. A revenue total is `sum_amount` on a module whose purpose is `invoice`
   or `payment_in`, while `@org` has no admin answer. It gets the line of
   the default. A test proves both sides of each condition.
3. A failed read adds no line. A test proves it.
4. No tool waits for an answer. Each member with CRM access gets a CLARIFY
   block (CRM-Q32-8, which amends this item on 2026-10-18).
5. Each pinned parameter stays. `test_tool_schema_diet.py` stays green with
   no edit.

Files: `acb_skills/crm_tools.py`, `acb_skills/addendum.py`,
`routes/crm/field_sql.py` (the 422 detail) and `tests/unit/test_crm_agent.py`.
Gate: AGENT-SAFE. Size: S. Migration: none.

**CRM-Q32-7 · The Knowledge page (a stub).** ⚠️ NOT dispatchable until
WS-61 specifies a writer of a system page in `knowledge_base.md`. That spec
owns the writer, so this slice adds none of its own. The intent, for the
day it opens:

1. With Knowledge on, an answer writes one page in the `company` space,
   or replaces it. Its title is "How our CRM data is organised". The CRM
   builds it from the org-facts read. The author is the system, and the
   page is read-only.
2. With Knowledge off, the CRM writes no page.
3. `search_company` finds the page.

Files, fences and verification: decided with that writer. Gate: AGENT-SAFE
to build, later. Size: S. Migration: none.

**CRM-Q32-8 · The chat asks before it answers (owner direction,
2026-10-18).** This amends the rule of §18.14.5 "never blocks, never asks in
the chat". Each member with CRM access now learns of an open question before
the answer, and can answer it on a card. It also amends item 4 of CRM-Q32-6
(below, "The fence of CRM-Q32-6").

**Owner direction (2026-10-18, in chat), first part.** When a question of a
user depends on a field that nobody answered, the chat asks that question
first. The CRM then takes the answer at once, and the chat gives its final
answer. Follow-up questions come before the final answer, for the best
accuracy. A user can change each answer in the CRM app if it was wrong.

**Owner direction (2026-10-18, in chat), second part.** When a user asks a
question about data that is not clear, the chat tells the user. The user
can then say which data the setup of the CRM needs. This also helps to close
the questions of the section Open questions.

**Who may do what.**

| Member | Sees the question | Gets the card | The choice |
|---|---|---|---|
| A CRM admin | Yes | Yes | An **answer**. It writes the org fact through the one answer route |
| A member with CRM access who is not an admin | Yes | Yes | A **proposal**. It changes this member's answer only, and waits for an admin |
| A member with no CRM access | No. The CRM tools refuse the member already | No | None |

**The flow.**

1. A CRM tool finds that its answer depends on an open question. Two cases
   do this today (CRM-Q32-6). A key word with an open part gives 422
   `no_key_field`. A revenue total runs while nobody answered `revenue`.
2. The gateway puts the id of the question in the detail of that 422, as
   `question`, beside `href`. The id of the revenue default is `revenue`.
3. The tool reads a new route, `GET /crm/questions/ask?ids=<id>`, as the
   member. `ids` takes at most 2 ids. The route needs the CRM access rule
   (`access.require_crm_access`), not the admin permission. With `all=1`,
   `ids` matches an answered id too, for a change (below).
4. The route gives each question with its sentence and why it matters. It
   gives the choices (field label, fill and masked samples), `can_answer`
   and `my_proposal`. `can_answer` is true for a CRM admin. `my_proposal` is
   the open proposal of this member, if any. It never gives the proposals
   of other members.
5. The tool answer holds one CLARIFY block for EVERY member. It first tells
   the member in plain words what is not clear, and why it matters. It
   uses the question sentence and the sentence of why. Then it holds the payload of
   `ask_questions`, ready to send. It names `crm_answer_question` and says
   to run the read again after the choice.
6. The model tells the member, shows the card, and the member picks an
   option.
7. The model calls `crm_answer_question(question_id, choice)`. The tool calls
   `POST /crm/questions/{id}/reply`. The server decides by the permission of
   the caller, never by the tool. It decides BEFORE any write:
   - for a CRM admin, it runs the code of `POST /crm/questions/{id}/answer`,
     so the one plan seam stays;
   - for each other member with CRM access, it records a proposal (below)
     and writes nothing in the plan.
8. The model calls the read again and gives the final answer. The answer
   names the fact it used. For an admin: "Collection, sum of IP Basic Amount
   (you set this field as the amount)". For a member: "This uses IP Basic
   Amount, as you chose. A CRM admin can confirm it for everyone."

**Any other answer of the read** (403, 404, and 409 in Native mode) gives
the default line of CRM-Q32-6, and no card. Each case still tells the member
what is not clear, in one line.

**A proposal.**

- **The override in the answer.** A proposal changes no plan. The reply
  gives the tool the real field key, the purpose word or the module of the
  choice. The model then calls the read again with that key in place of the
  key word. An example is `measure='sum'` with `field='IP'`. For revenue,
  the model reads the chosen module. The aggregate takes a field key today,
  so this needs no new parameter and stores nothing.
- ⚠️ **A note for the builder.** On an overlay, `sum_amount` does not read
  `field` (`aggregate.py:666-668`). So the override always uses
  `measure='sum'` with `field=<key>`, never `sum_amount`.
- **Only the proposing member.** While the proposal of a member waits,
  `my_proposal` gives it to that member, and each run of that member uses
  it and says so. No other member gets it, and no org fact changes.
- **An override applies to an OPEN question only** (coordinator decision,
  2026-10-18). On an answered part, the choice of a member is stored as a
  proposed change for the admin. The run of that member keeps the org fact,
  and says one line: "Your suggested change is waiting for a CRM admin."
- **The store.** The cursor row `zoho:questions` gains `proposals`:
  `{question_id: [{value, member, at}]}`. `member` is the email key of the
  member from `UserContext`, never from input. Each question keeps the 5
  newest proposals. The org comes from the session. No new table, and no
  migration.
- **The write idiom.** The member path of `/reply`, and each clear, lock
  the cursor row first, in one transaction:
  1. Insert the row `(org, 'zoho:questions')` if it is absent, with
     `ON CONFLICT DO NOTHING`.
  2. Lock it with `SELECT ... FOR UPDATE`, through a new
     `runs.lock_cursor(db, org, module)`.
  3. Read the list, change it, and write it with
     `runs.merge_cursor_entry(db, org, QUESTIONS_ROW, 'proposals', qid, list)`.
- **The lock order.** An admin write takes `lock_plan` first, then the
  cursor row. The member path takes only the cursor row. So no two paths
  wait for each other in a loop.
- **The step never writes `proposals`.** `merge_cursor_keys` never carries
  `proposals`, and `step_state` and `seen_keys`
  (`crm_sync/questions.py:774-808`) never return it.
- **A second proposal of one member** for one question replaces the first.
  Two members with different proposals both show.
- **The hold.** A proposal holds the question for that member, as
  `@default` does. The next run of the member gets no card for it, and uses
  the proposal.

**What the admin sees.**

- **The card in Open questions** shows each proposal: "Proposed by <name> ·
  <when>", with the value and a one-click Confirm. A non-admin never reads a
  name or an email of a proposal.
- **The name.** The server reads `<name>` through the one read of the
  member directory: the query of `people` that `assignees.person_names`
  runs (`routes/projects/assignees.py:96-146`). The slice moves that query
  into a shared `routes/people/core.names_of(db, emails)`, and both callers
  use it. A second copy of the query would be a second seam. With no name,
  the card says "A member", never the email.
- **Confirm** calls `POST /crm/questions/{id}/answer` with the value of the
  proposal. Undo of the answer does not bring the proposals back.
- **Each admin write clears.** The server clears the proposals of a question
  on EACH admin write of that part: `/answer`, `/reply` as an admin, the
  catalogue PUT, accept-best and dismiss. It also drops a proposal whose
  value equals the current answer.
- **The tab Open (n)** gains the sort "Proposed first".
- **My Day.** The questions step (CRM-Q32-4) stores a top-level
  `proposals_seen`: the sorted list of `qid|member|at`. A proposal is new
  when it is not in that list. Only the step writes `proposals_seen`. The
  step sets `new_at` when a proposal is new, and writes `proposed`, the
  count of new proposals.
- **The card.** Today `card_of` (`crm_sync/questions.py:810`) gives `None`
  when `seen` is empty. It now also raises a card when there are new
  proposals. So a proposal on an answered part still reaches the admin. The
  card says "2 answers proposed by your team". The rule of one card a day at
  most stays.
- **CRM-Q32-9b.** The picker of a sum shows the proposals of its question
  too, with Confirm.

**The card.**

| Part | What it holds |
|---|---|
| `header` | The label of the module and the part, for example "Collection: amount" |
| `question` | The question as a full sentence: "Which field holds the amount of a payment in Collection?" |
| The text under the question | Why the AI asks, and what the answer changes: the sentence of why (§18.14.3). For a member who is not an admin, one more line: "A CRM admin confirms your choice for everyone." |
| `options` | Up to 3 choices of the question. Each label holds the field label, the fill and up to 2 masked samples, for example "IP Basic Amount (52% filled, such as 12400)". The best choice has `recommended: true` |
| Two more options | "None of these" (`none`), and "Use the default" (`@default`) |
| `multiSelect` | `false` |
| `allowFreeformInput` | `false` |

- **The key of each option.** `ask_questions` cuts a label at
  `OPTION_LABEL_MAX` (100, `ask_tools.py:157`), so a cut label maps to no
  option. So the CLARIFY block gives the key of each option beside its
  label. The model sends the key, never the label.
- **The words.** The copy never names the internal model. It says "the AI".
  The branch `crm-questions-copy` removes each "Jev" from the screens of
  §18.14.9 and adds their scan, so this slice does not touch them.
- **A sum.** Some modules can sum several fields (CRM-Q32-9). Their key
  question adds one line: "If the amount is a sum of fields, a CRM admin
  can set it in CRM settings." It names `href`. The chat card offers no
  sum, because a sum needs a list of check boxes.

**The limit of cards in one run.**

- One card for each question in a run, and at most 2 cards before the final
  answer. The limits are the same for each member.
- **Why a ContextVar alone fails.** `copilot_agent._in_run_context`
  (`copilot_agent.py:103-120`) runs each tool call in a fresh copy of the
  run context. A `ContextVar.set()` in one tool call is lost before the
  next call.
- **The design.** The run boundary opens a fresh mutable holder for each
  run, beside `refuse_cards_for_run` (`executor.py:4153`). A new
  `crm_tools.open_asks_for_run()` sets a ContextVar to a new `CrmAsks`
  object, with the set of ids asked. A copy of the context points at the
  same object, so a tool changes it in place, and the next call sees it.
- The default of the ContextVar is `None`. With `None`, the tool gives no
  card, only the line of what is not clear and the default. So a run that
  did not open the holder never asks.
- ⚠️ A mutable object as the module-level default of the ContextVar is
  forbidden. It would be shared by each run and each org.
- After the limit, the tool gives the line of what is not clear and the
  default.

**With no card channel.** `cards_refused()` (`ask_tools.py:239`) gives the
line of what is not clear and the default, and no card. A WhatsApp run is
one example.

**"Use the default" in the next run.** Path B2 of `ask_questions` sends the
answer of the card as the next message, which is a new run. So the choice
must survive the run, or the next run asks the same question again.

- **Option A, recommended.** "Use the default" is a reply. The model sends
  `@default` to `crm_answer_question`. The route writes nothing in the plan
  and records no proposal. It holds the question for that member for
  `DEFAULT_HOLD_HOURS` (24), in Redis through
  `acb_common.tenant_redis.get_tenant_redis` (R5 c). The key holds the
  member and the question id.
- While the hold lasts, `GET /crm/questions/ask?ids=` marks the question
  `held: true` for that member. The tool then gives the default line and no
  card.
- **Option B.** The tool keeps the choice for the thread, with a TTL. It
  needs a store of the thread in the tool, which does not exist.
- Option A is recommended. The server keeps the state, the tool stays
  stateless, and one fence proves it.

**The number check.** The card is a display call, so the check of CRM-Q29
reads its numbers. Fix round 4 of CRM-Q29 says so. Each number of an option
label comes from the CLARIFY block, which is a CRM read, so each number
traces to a source. Fix round 5 lets a choice label such as "Top 10" pass.
Rounds 4 and 5 merge as #1133.

**Change an answer.**

- In the CRM app, the tab "Your answers" changes each answered part
  (CRM-Q31-4, absorbed into CRM-Q32-3).
- In the chat, `crm_answer_question` takes the id of an answered part too,
  with a new value. For an admin, `/reply` then accepts an id that
  `GET /crm/questions?all=1` lists with `current`, for a `purpose`, a
  `key_field` or `revenue`. It writes through `catalogue.write_answer`, as
  the PUT does. For a member, it records a proposal of a change.
- A `slot` or a `stage_value` that is answered changes in the CRM app only,
  through Suggestions and the Field map.
- The answer of the tool gives the Undo line of the route, for an admin.
- In the chat, `org_facts(app='crm', query=...)` shows the member the facts
  in use. The final answer names the fact it used.

**The tool.** `crm_answer_question(question_id: str, choice: str)`. One
tool serves both: an answer for a CRM admin, and a proposal for each other
member with CRM access. The server decides.

- `choice` is the key of the option that the member picked: a field key, a
  purpose word, a revenue word, `none` or `@default`. The server reads the
  question again and checks the key against its options. So the model
  cannot invent a value.
- A key that no option has writes nothing.
- It loads with the `crm` skill family, as `org_facts` does
  (`skill_families.py:202`). The gateway gates it by `CRM_QUESTIONS_ORGS`.
  The core floor of `test_tool_schema_diet.py` does not change, and the
  test pins the parameters of the new tool.
- It is not a record write, so `MIRROR_RECORD_WRITES` does not take it in
  Mirror mode.
- It makes no decide call. The question, the choices and the samples come
  from the read of CRM-Q32-1.

**The routes.**

| Route | Who | What |
|---|---|---|
| `GET /crm/questions/ask?ids=` (new) | The CRM access rule | The questions of the chat card, with `can_answer`, `held` and `my_proposal`. No name and no email of another member |
| `POST /crm/questions/{id}/reply` (new) | The CRM access rule | An answer for a CRM admin, a proposal for each other member, `@default` for each member. `@auto` gives 422 for each caller |
| `POST /crm/questions/{id}/answer` (exists) | A CRM admin only | Unchanged guards. Confirm of a proposal uses it. Each admin write clears the proposals of the question |
| `GET /crm/questions` (exists) | A CRM admin only | Gains `proposals` on each question: the display name, the value and the time |

Each route reads the org from the session, and the member from
`UserContext` (R5, R11). Each is behind `questions_allowed`.

**The admin predicate.** The `_GUARDS` of `/answer` are FastAPI
dependencies (`routes/crm/field_rules.py:94`). So a call of `_answer()`
(`routes/crm/questions.py:602`) from `/reply` does not run them.

- Both new routes take `dependencies=[Depends(require_crm_mirror),
  Depends(access.require_crm_access)]`, and call `_require_mirror(db, org)`.
- `/reply` takes the admin branch ONLY when
  `user.has_permission(ADMIN_PERMISSION)` is true. It is the permission of
  `_GUARDS` (`access.py:52`). `can_answer` of `/ask` uses the same call.
- The branch is chosen BEFORE any write. `_answer` takes the path of
  `stage:` with `@auto` (`questions.py:611`) before `_open_question`. A
  `slot:` answer writes a draft. So a member must never reach `_answer`.
- `/reply` refuses `@auto` with 422 for each caller. Undo stays on
  `/answer` and on the catalogue PUT.

**Withholding.** `crm_answer_question` is withheld wherever `org_facts` is:

- `_facts_withheld` (#1132) withholds both tools on a box that lists at
  least one org, for a run whose org is off the list.
- `addendum._dark_tools` (`addendum.py:662`) names it.
- The drop in `_add_crm_facts_block` (`_tool_injection.py:1524`) takes it
  out with `org_facts`.
- The `tool_scope` of `apps/agents/agent-orchestrator/config.json` and of
  `apps/agents/agent-crm/config.json` names it.
- `evals/trajectories/test_tool_scope_trajectory.py` adds it to
  `INJECTABLE_PLATFORM_TOOLS`, and the ceiling of `agent-orchestrator` goes
  from 23 to 24.

**The fence of CRM-Q32-6.** The test
`test_q32_no_tool_asks_in_the_chat_or_waits_for_an_answer`
(`test_crm_agent.py:1690`) refuses five words in `crm_tools.py`:
`ask_questions`, `ElicitationCard`, `elicit`, `wait_for` and `input(`. This
slice changes the fence on purpose (R7). It stops refusing `ask_questions`,
because the CLARIFY block names it. It keeps refusing the other four, so no
CRM tool waits.

Item 4 of CRM-Q32-6 now reads: "No tool waits for an answer. Each member
with CRM access gets a CLARIFY block (CRM-Q32-8)."

**CRM-Q32-8 · Done when:**

**Built 2026-10-18 on `crm-q32-8`, not merged.** Each item below has its test.
The fences are `tests/unit/test_crm_questions_chat.py`,
`tests/unit/test_crm_questions_chat_r8.py` (R8), `tests/unit/test_crm_agent.py`,
`tests/unit/test_org_facts.py`, `tests/unit/test_crm_answer_check.py` and
`components/crmQ32.test.ts`. Four notes from the build:

- A chat card asks a `purpose`, a `key_field` or `revenue` only. `/reply`
  gives 422 `not_in_chat` for a `slot` or a `stage_value`, for each caller.
  Each of them changes what records mean, so it keeps the preview of the
  CRM app (§18.14.6).
- A Redis outage on `@default` gives 503 with `Retry-After`. A failed read
  of a hold holds nothing, so the card shows again.
- A revenue total of one line, with no group, now gets the line of the
  default too. Before, only a grouped total got it.
- Item 19 waits for round 4 of CRM-Q29 (#1133, not merged). The card is no
  display call on this branch, so the check does not read it yet. The test
  proves that each number of a label traces to the CLARIFY block.
- The gate (fix round, 2026-10-18). `crm_answer_question` sends a pick only
  after this run showed the card of that question. With no card channel
  (a WhatsApp text chat) or no holder, it sends nothing. The chat then
  states the default and names Open questions. So a member's pick in the
  chat cannot change an answered part with no card first.
- A late pick (follow-up after #1140, and its security review). A card
  answered after the park window arrives in a new run. The card carries the
  question id and the key of each option. When the member answers the parked
  card late, the gateway records the key of the picked option in Redis, for
  the member and the org of the session, for 30 minutes. The gate of the
  next run takes one pick (GETDEL), and only of that option. A CLARIFY block
  records nothing. A batch run (a workflow, a dispatch, `/agent/run/async`)
  never holds `crm_answer_question` and never passes the gate. A fault of
  Redis fails closed. The gateway clears a record on each admin write.
- A run that does not hold `crm_answer_question` (a failed facts read, a
  `no_egress` run) shows no card. The assembly of a streamed run tells the
  holder (`mark_answer_tool`).

1. The 422 `no_key_field` of an open part carries `question`, the id. A test
   proves it.
2. `GET /crm/questions/ask` takes `ids` (at most 2), and returns only those
   questions. With `all=1`, `ids` matches an answered id too. A third id
   gives 422. A member with CRM access reads it. A member with no CRM
   access gets 403.
3. For each member with CRM access, `crm_aggregate` gives the CLARIFY block
   in both cases of step 1 of the flow. The block tells what is not clear
   and why, before the card. The payload passes the schema of
   `ask_questions`, and it gives the key of each option.
4. A read that gives 403, 404 or 409 makes no card. The tool gives the
   line of what is not clear and the default. A test proves each.
5. With `cards_refused()`, the tool gives the same line. A test proves it.
6. A run asks one question once, and at most 2 questions. A test calls the
   tool three times in one run, through `carry_run_context`. So each call
   runs in its own copy of the context. With no holder open, the tool gives
   no card.
7. `crm_answer_question` sends the key to `/reply`. A key that no option has
   writes nothing. In a test, `ask_questions` cuts the label of an option
   at 100 characters. The test sends the key of that option, and the reply
   still works.
8. `@default` writes nothing in the plan and records no proposal. It holds
   the question for that member for 24 hours. A test proves that the next
   run gets the default line, and that the question comes back after the
   hold.
9. For an admin, `/reply` writes through the code of `/answer`, also for an
   answered `purpose`, `key_field` or `revenue` id. A test proves it, and
   Undo.
10. For a member who is not an admin, `/reply` records a proposal and writes
    nothing in the plan. The reply gives the override, and the next read of
    that member uses it. A test proves that the plan version is the same
    after the call.
11. The store keeps 5 proposals for each question, the newest. A second
    proposal of one member replaces the first. Two members both show.
12. Confirm calls `/answer` with the value of a proposal, and the proposals
    of the question clear. `GET /crm/questions` gives each proposal with
    the display name from the server.
13. R8, the authority fences: a member who is not an admin never writes the
    plan, through the tool, `/reply` or `/answer`. A member with CRM access
    calls `/reply` once with each of these: `revenue`, a `key:` id, a `slot:`
    id, and a `stage:` id with `@auto`. Each test reads the plan version
    after the call, and it is unchanged. `@auto` gives 422 for an admin
    too.
14. R8, the tenancy fences: an admin of org B cannot answer a question of
    org A. A proposal of org B never shows in org A.
15. The override of a member never reaches the run of another member. A test
    runs two members on one question. A Python scan proves that no module
    other than `routes/crm/questions.py` and `crm_sync/questions.py` reads
    `proposals`, so `aggregate.compute` and the digest never see it.
16. Privacy: `GET /crm/questions/ask` never gives a name or an email of a
    proposal of another member. Only `GET /crm/questions`, for an admin,
    gives the display name. A test proves both.
17. The questions step stores `proposals_seen`, and a proposal is new when
    it is not in that list. The step sets `new_at` for a new proposal and
    writes `proposed`. `card_of` raises a card for a new proposal on an
    answered part. The My Day card names the proposals, still at most once
    a day.
17a. R8: two sessions propose on one question at once, and both proposals
    stay. A test asserts that `step_state` and `seen_keys` never return
    `proposals`.
17b. Each admin write of a part clears its proposals: `/answer`, `/reply`
    as an admin, the PUT, accept-best and dismiss. A proposal that equals
    the current answer drops. A test proves each.
17c. With no name in the member directory, the card says "A member" and
    never the email. A test proves it.
17d. On an answered part, the choice of a member is a proposed change. The
    run of that member keeps the org fact and gives the line "Your suggested
    change is waiting for a CRM admin." A test proves it.
18. A Python scan of the card copy in `crm_tools.py` finds no "Jev".
19. The number check passes a card with a fill and a sample in each label.
    `test_crm_answer_check.py` holds the case.
20. The tool is withheld as "Withholding" says. The trajectory eval and
    `test_org_facts.py` prove it.
21. `test_tool_schema_diet.py` pins the new tool. The core total stays under
    `CORE_SCHEMA_TOTAL_CEILING`, with no edit of the ceiling.
22. The fence of CRM-Q32-6 changes as "The fence of CRM-Q32-6" says.
23. No decide call: a test with a fake of `decide` counts 0 calls.

Files: `acb_skills/crm_tools.py`, `acb_skills/skill_families.py` and
`orchestrator/executor.py` (the holder). Also `acb_skills/addendum.py`, with
one line: tell the member what is not clear before a total that depends on
it. Also `orchestrator/_tool_injection.py`,
`apps/agents/agent-orchestrator/config.json`,
`apps/agents/agent-crm/config.json`, `routes/crm/questions.py`,
`routes/crm/field_sql.py`, `routes/crm/aggregate.py` (the My Day row),
`crm_sync/questions.py`, `crm_sync/runs.py` (`lock_cursor`),
`routes/people/core.py` (`names_of`), `routes/projects/assignees.py` and
`routes/shell/feed.py` (the card copy).

The frontend files are `lib/questions.ts` (the line "Proposed by" and the
sort) and `components/OpenQuestions.tsx` (Confirm). They wait for the branch
`crm-questions-copy`, as CRM-Q32-9b does.

The tests are `tests/unit/test_crm_agent.py`,
`tests/unit/test_crm_questions_answer_r8.py`,
`tests/unit/test_crm_questions_r8.py`, `tests/unit/test_crm_answer_check.py`,
`tests/unit/test_org_facts.py`, `tests/unit/test_tool_schema_diet.py`,
`tests/unit/test_feed_crm_kinds.py`, `components/crmQ32.test.ts` and
`evals/trajectories/test_tool_scope_trajectory.py`. Gate: AGENT-SAFE.
Size: L. Migration: none. Waits for: #1133 (CRM-Q29 rounds 4 and 5), #1132
(merged as `8e942dddb`), CRM-Q32-9a and `crm-questions-copy`. Narrow
reviewers: tenancy and authority, and the chat contract.

**CRM-Q32-9 · An amount can be the sum of several fields.**

**Why.** DEWiN's Collection (`Payment_Received`) splits each payment into
parts. Measured on production on 2026-10-18, read only, counts only:

| Field (label) | Key | Records with a value |
|---|---|---|
| Rent Net Amount | `Billing_Amount` | 4,482 of 8,681 |
| IP Basic Amount | `IP` | 4,482 of 8,681 |
| EB Net Amount | `EB_Net_Amount` | 3,966 of 8,681 |

- Rent Net Amount and IP Basic Amount are both set on 4,472 records. EB Net
  Amount is never set on a record with either of them.
- The three cover 8,458 of the 8,681 records (97%). Each alone covers 52%
  or less, so any one field undercounts the money in.

**A finding for the offer rule.** "Their filled rows rarely overlap" would
refuse Rent and IP, which overlap on 4,472 records. Those two are parts of
one payment, so the sum is right there. Overlap is not the risk. The risk
is two fields that hold the SAME money, such as a net amount and a total
amount, because a sum counts it twice. So the rule below measures coverage
and equal values, not overlap.

**The answer.** A `key_field` question of `amount` gains the choice "These
fields add up to the amount". The admin ticks 2 to 5 fields of the module.
Each must have the type `currency`, not `percent`.

- **The store.** The catalogue item holds the part as a list of field keys:
  `"amount": ["Billing_Amount", "IP", "EB_Net_Amount"]`. Only `amount` takes
  a list. `item_problem` accepts a list of 2 to 5 distinct keys, and only
  with `by: admin`. Code and the pipeline never write a list.
- **The composite part.** `catalogue.Field` and `field_sql.FieldRef` gain
  `parts`. A list part has a key, a label and a type of its own. The key is
  the keys joined with `+` (`Billing_Amount+IP+EB_Net_Amount`). The label is
  the labels joined with " + ". The type is `currency`. `KeyField` of the
  wire gains `parts`.
- **The read.** Today `entry_of` calls `src.field(list)`, which returns
  `None` with no error (`catalogue.py:709`). It learns a list. `problem`
  checks each key of a list. A key that is gone, or is not `currency`,
  makes the whole part `stale`.
- **The keys.** `check_parts` and `_bad_field`
  (`routes/crm/catalogue.py:392-402`) take a list, and each key must be
  `currency`. `AnswerIn`, `UndoModel` and `CatalogueChangeIn`
  (`catalogue.py:454`) take `str | list[str] | None`. Today each of them
  takes a string only.
- **The SQL, in the one seam.** A new `_amount(column, ref, prefix)` in
  `field_sql.py` builds the number of `@amount`. For a list it gives
  `CASE WHEN n_0 IS NULL AND n_1 IS NULL ... THEN NULL ELSE COALESCE(n_0, 0)
  + COALESCE(n_1, 0) + ... END`. Each `n` is `_number` with its own bound
  parameter, `{prefix}_{i}`. So the measure binds `agf_m_0` to `agf_m_4`.
- **Why the separator.** `prefix + digit` collides. `agf_k1` plus `0` is
  `agf_k10`, the key of filter 10, and `module_where` has no cap
  (`field_sql.py:677-683`). The separator `_` makes each name unique. No key
  reaches the SQL text, and no alias comes from user text.
- **Who reads it.** `measure_sql`, the number filter of `@amount` and
  `overlay_weighted` all call `_amount`. So `sum_amount`, the overlay
  (`overlay_amount`) and the digest, which reads totals through the
  aggregate, read the sum with no change of their own.
- **The key words.** `key_words` gives the composite `FieldRef` for
  `@amount`. `used_keys` gives the list for `keys`. `group_by=@amount` with
  a list gives 422 `composite_group` (recommended), because a sum has no
  single value to group by.
- **Null.** A record with no part set adds nothing, and `COUNT` does not
  count it. A record with one part set adds that part.
- **The words.** The tool line says "sum of Rent Net Amount, IP Basic Amount
  and EB Net Amount". The org-facts row comes from
  `routes/crm/facts.py:101-103`. It says "The amount of Collection is the
  sum of Rent Net Amount, IP Basic Amount and EB Net Amount."

**When the card offers it.** The choice shows when the module has 2 or more
currency fields, each with a fill of `SUM_FILL_FLOOR` (0.2) or more.

- The picker lists at most 12 of them, the most filled first, with the
  shared `Checkbox` of `src/components/ui/`. It ticks nothing at the start.
- **The check of a ticked set.** `GET /crm/questions/{id}/sum-check?fields=`
  refuses an unknown key, or a key that is not `currency`, with 422 before
  any SQL. Then it runs ONE bounded statement over the first 10,000 records
  of the module by id. It counts the records with any part set, and the
  records with 2 or more parts set. For each pair of parts, it counts the
  records where both are set and equal.
- The picker shows: "These 3 fields cover 8,458 of 8,681 records (97%)."
- A pair can hold the same value on half or more of the records that set
  both. Then the picker warns: "Rent Net Amount and Rent Total Amount hold
  the same value on 90% of records. A sum counts it twice." The admin can
  still save.

**Undo and "Your answers".** The value of an answer, of the PUT and of Undo
takes a list too. Undo of a list sends `"@auto"`, or the earlier value, which
can be a list. "Your answers" shows "Sum of 3 fields" with their labels, and
Change opens the same picker.

**Two slices.** CRM-Q32-9b shares three frontend files with the branch
`crm-questions-copy`, so the screens go in a slice of their own.

**CRM-Q32-9a · The backend of a sum. Done when:**

**Built 2026-10-18 on `crm-q32-9a`, not merged.** Each item below has its test.
Two notes. A sum check reads `GET /crm/questions/{id}/sum-check?fields=A,B`. The
card of an `amount` question carries `sums`, the fields of the offer rule.
`aggregate.py` changed one type only: `keys` takes a list.

1. For `amount` only, `item_problem` accepts a list of 2 to 5 distinct
   keys, with `by: admin`. A test proves a problem for each bad case. Bad
   cases: 1 key, 6 keys, a duplicate key, a list for `date`, `by: ai`.
2. `catalogue.build` reads a list into `Field.parts`, with its key, label
   and type. A gone key, or a key that is not `currency`, makes the part
   `stale`. A test proves it.
3. `field_sql._amount` is the one builder of the number of `@amount`.
   `measure_sql`, the `@amount` filter and `overlay_weighted` call it. A
   structural test proves that no other code wraps `@amount` in `_number`.
   Each bound name has the form `{prefix}_{i}`. A test with 11 filters and
   a list of 5 proves that no two names are equal.
4. R8: on a seeded module, `sum_amount` of a list equals the sum of the
   parts. The rows mix numbers, numeric strings, blanks and missing keys. A
   row with no part set adds nothing and is not counted.
5. R8: the overlay `sum_amount` and `weighted` read the list.
   `group_by=@amount` with a list gives 422 `composite_group`.
6. R8: a hostile key in a list gives 422 at the answer route, and never
   reaches the SQL text. The test sends `a'--`, `@amount` and a key of 300
   characters.
7. The sum check refuses a bad key with 422 before SQL. It is one
   statement, bounded at 10,000 records, with the org in its predicate. A
   test counts the statements. It needs a CRM admin and `questions_allowed`.
8. The answer route, the PUT and Undo take a list: `AnswerIn`, `UndoModel`,
   `CatalogueChangeIn`, `check_parts` and `_bad_field`. A test proves each.
9. The tool line and the org-facts row (`routes/crm/facts.py`) name each
   part. `key_words` and `used_keys` give the list.

Files: `crm_sync/catalogue.py`, `crm_sync/questions.py`,
`routes/crm/catalogue.py`, `routes/crm/questions.py`,
`routes/crm/field_sql.py`, `routes/crm/facts.py` and
`acb_skills/crm_tools.py`. The tests are `tests/unit/test_crm_catalogue.py`,
`tests/unit/test_crm_questions.py`,
`tests/unit/test_crm_aggregate_fields_r8.py`,
`tests/unit/test_crm_overlay_read_r8.py` and
`tests/unit/test_crm_questions_answer_r8.py`. Gate: AGENT-SAFE. Size: M.
Migration: none. Waits for: this spec merged. Narrow reviewer: SQL, for
`_amount` and the sum check.

**CRM-Q32-9b · The picker of a sum. Done when:**

**Built 2026-10-18 on `crm-q32-9b`, not merged.** Each item below has its test
in `components/crmQ32.test.ts`, and a mutation of each rule fails it. The
picker is `components/SumPicker.tsx`. The proposals of CRM-Q32-8 join the
picker when CRM-Q32-8 is built.

1. The card of an `amount` question offers the choice "These fields add up
   to the amount". It opens the picker of check boxes, as "When the card
   offers it" says.
2. The picker shows the coverage line and the warning of equal values from
   the sum check.
3. "Your answers" shows a list as "Sum of 3 fields" with their labels, and
   Change opens the picker. Undo sends a list back.
4. `components/crmQ32.test.ts` covers the picker, the warning and Undo.
5. The `visual-review` skill runs on the picker: light mode, compact
   density, a changed accent, and 375 px.

Files: `lib/questions.ts`, `lib/api.ts`, `components/OpenQuestions.tsx` and
`components/crmQ32.test.ts`. Gate: AGENT-SAFE. Size: S. Migration: none.
Waits for: CRM-Q32-9a and the branch `crm-questions-copy` merged.

**The merge order.** #1133 (CRM-Q29 rounds 4 and 5), then #1132, then this
spec, then CRM-Q32-9a, then `crm-questions-copy`, then CRM-Q32-9b, then
CRM-Q32-8.

#### 18.14.11 Owner calls

**Owner direction 2026-10-17: proceed with the recommendations (revenue
default billed, batch accept for purpose and key fields after a dry run,
one My Day card a day, masked samples).** So each slice builds to the
recommended answer below.

1. **The default meaning of revenue.** Recommended: Billed, until the org
   answers. This folds owner call 2 of §18.13.8 into a question of each org.
   The owner confirms the product default only.
2. **May the admin accept a batch of unsure guesses?** Recommended: yes, for
   `purpose` and `key_field` only, after the dry-run Modal. Each changes no
   record, and Undo restores it.
3. **The My Day card.** Recommended: on for each CRM admin, one card a day at
   most, `fyi` unless a money question is open.
4. **Samples to the admin.** Recommended: masked, as the owner direction
   says. The admin can open the record for the real value.

#### 18.14.12 Verification

- `bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"`
- `uv run pytest tests/unit/test_crm_questions.py tests/unit/test_crm_questions_r8.py tests/unit/test_crm_questions_answer_r8.py tests/unit/test_crm_catalogue.py tests/unit/test_crm_catalogue_r8.py tests/unit/test_crm_catalogue_put_r8.py -q`,
  with no test skipped.
- `uv run pytest tests/unit/test_crm_map_pipeline.py tests/unit/test_crm_map_pipeline_r8.py tests/unit/test_crm_map_plan_r8.py tests/unit/test_crm_map_suggest_r8.py -q`,
  with no test skipped.
- `uv run pytest tests/unit/test_org_facts.py tests/unit/test_org_facts_r8.py tests/unit/test_crm_agent.py tests/unit/test_tool_schema_diet.py tests/unit/test_feed_rank.py tests/unit/test_feed_crm_kinds.py tests/unit/test_feed_crm_kinds_r8.py -q`
- CRM-Q32-8 and CRM-Q32-9: `uv run pytest tests/unit/test_crm_agent.py tests/unit/test_crm_questions.py tests/unit/test_crm_questions_answer_r8.py tests/unit/test_crm_answer_check.py tests/unit/test_crm_catalogue.py tests/unit/test_crm_aggregate_fields_r8.py tests/unit/test_crm_overlay_read_r8.py tests/unit/test_tool_schema_diet.py tests/unit/test_org_facts.py tests/unit/test_crm_questions_r8.py tests/unit/test_feed_crm_kinds.py evals/trajectories/test_tool_scope_trajectory.py -q`,
  with no test skipped.
- `npx tsc --noEmit && npx vitest run src/app/crm src/components/ui` in
  `workbench/control_plane`.
- `uv run python scripts/affected_tests.py --run`

**The DB gate.** Each new R8 suite sets `pytestmark = _DB_GATE`, as
`test_crm_map_suggest_r8.py:71` does: `test_crm_questions_r8.py`,
`test_crm_questions_answer_r8.py`, `test_crm_catalogue_put_r8.py` and
`test_org_facts_r8.py`.

**The files that two slices share.** A slice that merges second takes the
change of the first, and runs the verification of both again.

| File | Slices |
|---|---|
| `crm_sync/questions.py` | CRM-Q32-1, CRM-Q32-2 |
| `routes/crm/questions.py` | CRM-Q32-1, CRM-Q32-2 |
| `routes/crm/catalogue.py` | CRM-Q32-1, CRM-Q32-2 |
| `crm_sync/map_pipeline.py` | CRM-Q32-1, CRM-Q32-2 |
| `acb_skills/crm_tools.py` | CRM-Q32-6 |
| `components/CrmRail.tsx`, `lib/settingsSections.ts` | CRM-Q32-3, CRM-Q32-4 |
| `retrieval/sources.py` (`crm_settings_href`) | CRM-Q32-4, CRM-Q32-6 |
| `routes/crm/field_sql.py` | CRM-Q32-1, CRM-Q32-6, CRM-Q32-8, CRM-Q32-9 |
| `acb_skills/crm_tools.py`, `routes/crm/questions.py`, `lib/questions.ts` | CRM-Q32-8, CRM-Q32-9 |

#### 18.14.13 Recorded risks

- **Mem0 `org:global` is one key for every org, with no RLS.** Never use
  it for org facts until D17 binds it to a tenant (§18.14.4).
- **A rank goes stale.** `ranked` names fields of the schema that the
  pipeline saw. The read drops a gone field, so a stale rank shows fewer
  choices, never a wrong field.
- **The org-facts tool reaches CRM runs only.** It loads with the `crm`
  family, so the core floor stays. Follow-up: make it a core tool once WS-23
  pays for it by a cut of another core tool. Until then, an agent of
  another app cannot read org facts.
- **A stored list meets old code (CRM-Q32-9).** Code from before CRM-Q32-9a
  fails `item_problem` on a list. So `check_kinds` gives 422
  `bad_catalogue` on each plan commit of that org
  (`mapping_plans.py:445-450`), until the code rolls forward. The
  mitigation is the release order. CRM-Q32-9a accepts a list one release
  before CRM-Q32-9b gives the admin a screen to store one. So each box runs
  the new backend before the screen exists.
- **CRM-Q32-9a is one-way once a list is stored.** The API of CRM-Q32-9a
  already stores a list: a CRM admin of an org on `CRM_QUESTIONS_ORGS` can
  send one through `PUT /crm/catalogue/{module}` or the answer route. After
  the first list is stored, do not revert CRM-Q32-9a. Code from before it
  gives 422 `bad_catalogue` on each plan commit of that org. To go back,
  first put each sum back with `"@auto"` or one field, then revert. No flag
  guards this, on purpose (the SQL review of 2026-10-18).

#### 18.14.14 Re-run the analysis on demand (CRM-Q32-10, 2026-10-19)

**Owner request, 2026-10-19:** "Would it be possible to rerun the analysis on
demand?" Built 2026-10-19. No migration and no new flag.

**What the admin sees.** The Open questions and Suggestions sections show a
"Re-run AI analysis" button. A press shows "Analysing…" and a progress line.
At the end, the page reads every CRM key again and shows the result in a toast.
The button hides when no step of the analysis can run for the org.

**What runs.** `POST /crm/analysis/rerun` calls
`crm_sync/scheduler.start_analysis`. It starts the same steps as the end of a
sync run: `start_mapping`, `start_labels`, and `start_questions` after the
mapping. There is no second pipeline. So each cap, each cost limit, each
`crm.map_*` mode and the payer rule still bind. The pipeline never replaces a
part with `by: admin`.

**One at a time.** A second press while an analysis runs returns that run with
`started: false`. A step that a sync run started is waited for, and is not
started twice. `GET /crm/analysis/status` returns the last run of the gateway
process and `allowed`.

**Guards.** The guards of the Field map apply: the CRM switch, `CRM_MIRROR`,
`admin:access:manage` and Mirror mode. The org comes from the session (R5,
R11). With no step to run, the route returns 404 `analysis_off`.

**The read cache fix of the same change.** `lib/dataCache.ts` now binds the
member and the org of the session (`bindIdentity(member, org)`). A
change of org empties the cache. Before this fix, a cached 404 `questions_off`
of org A hid the Open questions of org B in the same tab.

**Fences:** `tests/unit/test_crm_analysis_rerun.py`,
`tests/unit/test_crm_analysis_rerun_r8.py` (R8),
`src/app/crm/components/crmQ32_10.test.ts` and `src/lib/dataCache.test.ts`.

**Known limit.** The pipeline keeps a hash of the schema of each key. When the
data did not change, a re-run asks the AI nothing and rebuilds the questions
from the stored answers.

### 18.15 Answer first, clarify over time (CRM-Q33, 2026-10-18)

**Status (2026-10-18).** Built on `crm-q33-answer-first` as one batch, not
merged. It is dark behind the new org list `CRM_ANSWER_FIRST_ORGS`, which
ships empty. One migration, 283 (`crm_business_rules`). The spec audit gave
GO-NARROWED to the six parts below.

This section amends the flow of
CRM-Q32-8 (§18.14.10) for an org on the list only. An org off the list keeps
CRM-Q32-8 as it is.

**Owner direction (2026-10-18, in chat).** "Even when the open questions
have not been answered, the AI chat should start working using the AI's
best assumptions while having a natural conversation. Over time, it should
make the clarifications." "Where the CRM agent answers using ambiguous
fields, give the data with the caveats about how you arrived at those
numbers."

"Store their answers as preferences. Gather the answers both from
WhatsApp and from direct chat." "Be able to remap in case a user gave an
incorrect answer."

**Bottom line.** A total that depends on an open question never blocks. The
chat gives the figure on the best assumption, says how it got the figure,
and then asks one question after the answer. A member's own words become a
business rule only after the member confirms them. A WhatsApp member answers
by number, and code, never the model, matches the reply.

**The real case (DEWiN, production, read only).** Collection is the module
`Payment_Received`. Each record is "IP & Rent" or "EB" (`Payment_Type`). The
AI recommended Rent Net Amount (`Billing_Amount`, which is rent plus GST less
TDS).

The admin of DEWiN wrote: "All numbers I want to see should be net of
GST. Electricity and property rent are pass-through. IP is my real earning."
The correct fields are `IP` (IP Basic Amount), `Rent` (Rent Basic Amount) and
`EB_Total_Amount` (EB Basic Amount), and their sum is the amount.

`IP_Total_Amount` is "IP (Basic + GST)", and `Any_other_Deduction` is "IP
GST". The fixtures of both test suites use this shape with synthetic values.

#### 18.15.1 Part 1: answer first

- `GET /crm/questions/ask` gives `answer_first`, `assume` and
  `suggested_sum` to an org on the list. `assume` holds the field keys, the
  words of how (each label with its evidence), the words of why, and one
  alternative field.
- The server picks the assumption in this order. A member's own proposal
  comes first, as the override of CRM-Q32-8. Then the sum that a rule points
  at, then the recommended choice, then the most filled choice.
- `crm_aggregate` reads the total on the assumption. Two or more fields
  read as ONE sum in one aggregate: `field=IP+Rent+EB_Total_Amount`.
  `FieldScope.ref` builds the composite of CRM-Q32-9 from 2 to 5 currency
  fields of the module, and refuses each other key.
- The tool answer holds the figure, then a note. The note starts with "SHOW
  THIS NOTE". It says "How I got this", "This assumes", and the figure of
  the alternative, which costs one more read. Each figure of the note reads
  in lakh and crore ("₹45.3 lakh", "₹1.35 crore"), never million. Then it
  holds ONE follow-up.
- On the web, the follow-up is the card of CRM-Q32-8, after the answer. Its
  last option is "Keep this for now", which holds the question for 24 hours.
  The card gate and the late pick of CRM-Q32-8 stay as they are.
- One answer asks one question at most. The question of the total takes it
  first, so a revenue line inside the same answer gives its note only.

#### 18.15.2 Part 2: WhatsApp

- WhatsApp has no card. The WhatsApp run of an org on the list opens a
  holder of its one follow-up (`crm_tools.open_text_asks`). The tool only
  names the question in the holder, and never writes the options.
- After the run, `bot_run` calls `routes/crm/text_asks.offer`. The server
  builds the question again, with the same steer, and numbers its options
  ("Reply 1, 2, 3 or 4").
- The server keeps a pending ask in tenant Redis for 24 hours. The key holds
  the org (the tenant prefix), the member and the channel. The value holds
  the question id, and the key and the label of each option that it built.
- The member's next message reaches `text_asks.settle` before any model run.
  Code matches a number, or the exact label of an option. The pick goes
  through `questions.reply_as`, the door of the web pick, so an admin answers
  and each other member proposes.
- A reply that matches nothing goes to the chat as normal. The ask is used
  up either way (GETDEL). A question id or an option never comes from the
  text alone.
- A WhatsApp run of an org on the list holds `crm_answer_question`, because
  the holder is open. There it only names a question for the gateway to ask,
  because `cards_refused` closes the gate of a pick.

#### 18.15.3 Part 3: business rules

**The decision: a tenant table of its own.** A rule is short free text, such
as "All amounts net of GST". A member who is not an admin writes a rule for
themselves. The mapping plan is the admin's store, with versions, one lock
and `by: admin` on each part. A member's rule in the plan would break that
authority, and each rule would make a plan version.

So migration 283 adds
`crm_business_rules`, tenant-scoped with FORCE row level security, expand
only (R6). Migration number 283 was free on `origin/main` (282, #1142) and on
each open branch on 2026-10-18 (R1). Check it again at merge.

- `routes/crm/rules.py` is the one writer. A CRM admin adds, changes and
  removes an org rule. Each member with CRM access does so for their own
  rules, and never reads another member's rule.
- The CRM start over keeps the rules (`RESET_KEEPS`), because a rule
  describes the business and not the old Zoho account.
- The tool `crm_propose_rule(text, scope)` saves NOTHING. It holds the rule
  in tenant Redis for 24 hours, for the member's confirm. On the web, the
  confirm is a card (`crm_question` of the form `rule:<token>`), and its pick
  goes through the card gate of `crm_answer_question`. On WhatsApp, the
  confirm is "Reply YES to save" through the pending ask of part 2.
- The confirm reads the words from the server's hold, never from the
  request. A rule from tool results or CRM data is never held. At least 3
  in 4 of its words must be the member's own words of the run.
- The org-facts provider gives each rule as subject `rule:<slug>`. So each
  rule reaches the CRM facts block of a chat run. The org's rules also reach
  the questions of the key parts of the mapping pipeline, as the corrections
  of the user.
- A rule that asks for amounts net of GST steers part 5.

#### 18.15.4 Part 4: remap

What CRM-Q32 gives already: "Your answers" changes each part in use, with
"Let Metorite choose" to clear it. What CRM-Q33 adds:

- Each part that an admin set shows who set it and when: "Set by Asha Rao ·
  3 hours ago". Each admin write records it under `answered_by` of
  `zoho:questions`. The name comes from the member directory, or "A member",
  never an email.
- An amount card offers the sum that the rules point at as one choice. On
  DEWiN it reads "Use the sum: IP Basic Amount + Rent Basic Amount + EB Basic
  Amount".
- A section "Business rules" in CRM settings, for each member in Mirror
  mode, adds, changes and removes rules. It also lists the member's own
  choices in the chat, each with Clear (`GET /crm/questions/mine` and
  `DELETE /crm/questions/{id}/mine`).
- In the chat, "use Rent Basic Amount instead" calls `crm_answer_question`.
  With no card shown in this run, it saves nothing and shows the card of the
  question again. The member's own pick on that card then goes through the
  same door.

#### 18.15.5 Part 5: the evidence of GST and TDS

- `field_sql.gst_check` is ONE bounded statement over the first 10,000
  records of the module. It checks each pair of money fields for the ratio
  1.18, and each field for basic plus GST, less TDS when TDS is set.
- A relation counts when it holds on 90% or more of at least 5 records that
  set its fields. A field with no relation takes the words of its label:
  "+ GST", "Basic" and "Net".
- The card shows "Includes GST", "Excludes GST", "After TDS" or "The GST
  alone" on each money option.
- With a rule net of GST, the fields that exclude GST lead the short list,
  and the first is the recommendation. No field with GST stays on the short
  list. When two or more of them each fill 20% and none fills 90%, their sum
  is `suggested_sum`.
- On DEWiN's fixture, the card lists IP, Rent and EB Basic Amount, and the
  recommendation is their sum.

#### 18.15.6 Part 6: copy

The note, the question and each line say "the AI" and plain words. No text
that a member reads names the internal engine, a tier or a decide call.

#### 18.15.7 Done when

| # | Criterion | Fence (R7) |
|---|---|---|
| 1 | A total that depends on an open question answers first, with the note and one follow-up after it | `test_crm_answer_first.py::test_the_answer_comes_first_with_its_note_and_one_question_after`, and the R8 case over the real router `test_the_chat_answers_dewin_first_with_the_note_and_one_question` |
| 2 | Off the list, CRM-Q32-8 stays | `test_off_the_list_the_chat_still_asks_first`, `test_off_the_list_nothing_of_q33_shows` (R8) |
| 3 | One question for each answer, none while held | `test_a_second_total_in_one_run_asks_no_second_time`, `test_a_held_question_gives_the_figure_and_the_note_and_no_question`, `test_a_revenue_total_notes_the_default_and_takes_the_one_question` |
| 4 | A sum of the assumption reads in one aggregate, and a bad key is 422 | `test_the_assumed_sum_reads_in_one_aggregate_and_is_the_sum_of_the_parts` (R8) |
| 5 | WhatsApp: the tool names the question, and the gateway asks it and matches the reply | `test_whatsapp_names_one_question_for_the_gateway_and_writes_none`, `test_a_whatsapp_reply_records_a_member_s_proposal_and_writes_no_plan` (R8), `test_a_whatsapp_reply_of_an_admin_writes_the_answer` (R8) |
| 6 | A forged option of a reply records nothing | `test_a_reply_picks_an_option_only_by_its_number_or_its_label` |
| 7 | A reply with no pending ask goes to the chat | `test_a_reply_with_no_pending_ask_goes_to_the_chat` |
| 8 | The pending ask of another org, or another member, is never read | `test_the_pending_ask_of_another_org_is_never_read`, `test_the_pending_ask_of_another_member_is_never_read`, `test_a_pending_ask_of_org_a_is_never_settled_in_org_b` (R8) |
| 9 | A rule from tool data is never held, and a rule needs the confirm | `test_a_rule_from_tool_data_is_never_even_held`, `test_the_confirm_goes_through_the_card_gate`, `test_a_held_rule_saves_nothing_until_the_member_confirms_it` (R8), `test_a_whatsapp_yes_saves_the_held_rule_and_nothing_else_does` (R8) |
| 10 | The authority and the tenancy of the rules | `test_the_authority_and_the_privacy_of_the_rules` (R8) |
| 11 | Rules reach the org facts of each member, and never another member's | `test_the_rules_reach_the_org_facts_of_each_member` (R8) |
| 12 | Who set an answer, and a member's own choice and its clear | `test_an_admin_answer_shows_who_set_it_and_when`, `test_a_member_lists_and_clears_only_their_own_choice` (R8), `components/crmQ33.test.ts` |
| 13 | The evidence of DEWiN, and the steer of a rule net of GST | `test_the_evidence_of_each_money_field_of_dewin`, `test_with_a_net_of_gst_rule_the_three_ex_gst_fields_lead_and_their_sum`, `test_dewin_with_net_of_gst_recommends_the_sum_of_the_three_ex_gst_fields` (R8) |
| 14 | No member-facing text names the engine | `test_no_user_facing_text_of_q33_names_the_engine`, `components/crmQ33.test.ts` ("Jev", "tier", "decide") |
| 15 | The migration: found by content, FORCE row level security, its checks | `test_the_migration_is_found_by_content_and_forces_row_level_security` (R8), `test_tenant_coverage.py`, `test_crm_reset_r8.py` |
| 16 | The schema test pins the rule tool, and the run assembly withholds it off the list and in a batch run | `test_tool_schema_diet.py`, `test_org_facts.py`, `evals/trajectories/test_tool_scope_trajectory.py` (ceiling 25) |

#### 18.15.8 The flip, and what is not done

**The flip.** A name in `CRM_ANSWER_FIRST_ORGS` spends no model call, so it
is the grant `enforcement-flip`. The org needs `CRM_QUESTIONS_ORGS` and
`CRM_CATALOGUE_ORGS` too. Apply migration 283 before the flip.

**Not done in this batch.**

- A new rule does not ask the mapping pipeline again. The cache key of a
  module does not hold the rules, so the next re-ask of that module reads
  them.
- A member's purge does not remove the member's own rules yet.
- A late pick of a rule card in a later run passes the gate only while the
  hold lasts. A hold from a WhatsApp run has no web card.
- Only "net of GST" steers the recommendation. Other rules reach the AI as
  text and the facts block.
- The number format of the org (lakh and crore, or million) is another
  builder's work, on the branch `number-system`. This batch writes only the
  figures of its own note in lakh and crore.

#### 18.15.9 Verification

- `bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"`
- `uv run pytest tests/unit/test_crm_answer_first.py tests/unit/test_crm_answer_first_r8.py tests/unit/test_crm_questions.py tests/unit/test_crm_questions_chat.py tests/unit/test_crm_questions_r8.py tests/unit/test_crm_questions_chat_r8.py tests/unit/test_crm_agent.py tests/unit/test_org_facts.py tests/unit/test_org_facts_r8.py tests/unit/test_crm_reset_r8.py tests/unit/test_tool_schema_diet.py tests/unit/test_skill_toggle_enforcement.py tests/unit/test_org_access_enforcement.py evals/trajectories/test_tool_scope_trajectory.py -q`,
  with no test skipped.
- `npx tsc --noEmit && npx vitest run src/app/crm src/components/ui` in
  `workbench/control_plane`.

#### 18.15.10 Fix round 1 (the security review of #1151, 2026-10-19)

The review returned NOT-READY with two P0s. Both are closed, with the P1,
the two P2s and the note.

- **P0: a pick needs the member's click.** A card that was only shown
  opened the gate of a pick before. So the model could hold a rule and send
  "save" with no click. Now the tool registers each card that it builds
  from the server's read. `ask_questions` hands the gateway's answer of the
  member's click to `crm_tools.record_card_answer`. The pick counts only
  for that card, its exact question text and one of its labels, and the
  gate takes the key once (`CrmAsks.use_pick`). A typed answer is no pick.
- **The rule card shows the stored words.** The server builds the question
  of a rule card from the held row. A card with other words records no
  pick, live or late (`questions._rule_label`).
- **P1: every word of a rule.** `member_said` needs each word, number and
  negation of the rule in the member's own words of the run. Only glue
  words such as "the" and "of" may differ.
- **P2: a parked act owns the next WhatsApp message.** While an act is
  pending, the CRM's pending ask does not settle. A run that parked an act,
  or whose reply asks its own numbered choice, offers no CRM question and
  drops an earlier one.
- **P2: the purge reaches the CRM.** The member's own rules go
  (`_PURGE_DELETES`). An org rule keeps no address of the member. In
  `zoho:questions` the member's proposals go, and the record of who set an
  answer keeps its time and loses the address. The member's CRM keys leave
  tenant Redis. A fence fails when a new table keyed by a member email is
  not in the purge.
- **The note goes in when the model leaves it out.** The tool registers
  each note in the holder of the run. On the web, `executor._sse` watches
  the text, and `executor._crm_note_events` adds the note before
  RUN_FINISHED. On WhatsApp, `bot_run` adds it to the reply.
  `answer_check.py` does not change.

Fences: `tests/unit/test_crm_answer_first.py`,
`tests/unit/test_crm_answer_first_fix1.py` and
`tests/unit/test_crm_answer_first_r8.py`. Six mutations, one for each rule,
each fail a test.

### 18.16 CRM answers are consistent and fast (2026-10-19)

**Status (2026-10-19).** Built on `crm-answer-consistency` as one batch, PR
open, not merged. No migration and no new flag. The term questions and the
alias facts reach only an org on `CRM_QUESTIONS_ORGS`. The WhatsApp
question needs `CRM_ANSWER_FIRST_ORGS`, as CRM-Q33 part 2 does.

**The incident (production, web chat, 2026-10-19).** A member asked twice
for the total of one fee for one region "for the month of September". The
chat gave two different answers, and both were wrong.

- The first run took 890 s and made 48 tool calls. It filtered on a field
  that the member did not name, and it summed a sparse field.
- The second run was fast, used the right field, and read the year before.

**The cause of the 890 s.** The gateway log gives each time in UTC. The
run wrote the answer at 11:04:51 UTC. Then `ask_questions` waited 419 s
for the member's click on the follow-up card of CRM-Q33. The wait ran from
11:04:52 UTC to 11:11:51 UTC. The run did two more rounds after the click.

Before the answer, 22 model rounds of reads took 337 seconds. They made 24
`crm_aggregate` calls and 10 `crm_list_fields` calls, 4 of them in one
round for one module. They also made 9 `crm_get_module_record` and 7
`crm_list_module_records` calls.

**Owner directives (2026-10-19, in chat).**

- "Generic, for every future org." No org's name, field, word or value
  goes in product code, prompts or guidance. Each comes from the org's own
  catalogue, labels, values and facts at run time.
- "Ask when the AI is genuinely unsure." The confidence rule of part 4
  takes the place of "always answer first" for a word of the member.

#### 18.16.1 Part 1: today's date in each chat run

- `acb_common.today.today_line` gives one line: "Today is Monday, 19
  October 2026 (Asia/Kolkata)."
- `executor._context_preamble_parts` adds it last. That builder serves the
  web stream and the batch path of WhatsApp, so both channels get it.
- Metorite keeps no zone for an org, so each org reads `Asia/Kolkata` until
  an org zone exists.
- The CRM guidance gains `addendum.CRM_PERIOD_LINE`. A month or a quarter
  with no year is the most recent one that has started. The answer names
  the year. This rule decides the year, so a month with no year is never a
  question.

#### 18.16.2 Part 2: a follow-up card never holds the run

- `CrmAsks.follow_ups` records each card that the tool offered AFTER an
  answer (`_follow_up`).
- For such a card, `ask_questions` passes `park_after` of 2 s
  (`FOLLOW_UP_PARK_SECONDS`) to `executor.wait_user_future`. The run parks
  and ends, and the member's later pick takes the late path of CRM-Q32-8.
- The run adds the missing note of the answer before the card. A parked
  run never reaches the add before RUN_FINISHED.
- A refused early park tries once more at the normal window
  (`CHAT_ASK_PARK_SECONDS`). A card that asks BEFORE the answer still
  waits. With `CHAT_DURABLE_ASKS` off, the wait is as before, because no
  late path exists.

#### 18.16.3 Part 3: a cache and a budget of reads

- The holder of the run (`CrmAsks` on the web, `TextAsks` on WhatsApp)
  keeps `RunReads`.
- A second `crm_list_fields` of one module and one page reads nothing. It
  answers the first list and the line `FIELDS_CACHED_NOTE`.
- The budget: 50 `crm_aggregate` calls (`AGGREGATE_BUDGET`) and 200 CRM
  reads of all the read tools together (`READ_BUDGET`). CAPS-4 (task 5431)
  raised them from 8 and 20. A read past it reads
  nothing and answers "Answer with what you have, and state the
  assumption".
- **A question of several parts** (built 2026-12-22, task 3726, not merged).
  One call of `crm_aggregate` with `fields` gives up to 5 measures of one
  breakdown (CRM-Q25e part 2). So 5 measures over 8 months spend 1 of the 50
  totals. One call for each figure spends 40, and that fits too. This task
  changed no limit, no parameter and no tool text.
- For an org on `CRM_MODULE_FIND_ORGS`, the line at the budget
  (`BUDGET_LEFT_LINE`) also tells the model to list the parts that it did
  not read, and to offer to go on. The next message of the member opens a
  new budget. Off the list, the line is the line of before, byte for byte.
- Limits: a split takes one measure word for all its fields, on one module,
  with one group field. Measures in two modules take two calls.
- Fences: `test_five_measures_over_eight_months_take_one_total` and
  `test_a_reply_at_the_cap_says_what_is_left` in `test_crm_large_reads.py`.
  `test_five_measures_of_one_site_over_eight_months_in_one_call` in
  `test_crm_two_group_r8.py` reads a real database.
- A run with no holder (a batch run off the answer-first list) has no
  cache and no budget, as before.

#### 18.16.4 Part 4: the org's own word for a figure

- `crm_aggregate` takes `term`, the member's own word for a figure, on a
  module. The tool reads `GET /crm/terms/resolve` first.
- `crm_sync/terms.candidates` gives the money fields of the module that
  match the term. A field matches when its label or key holds each word of
  the term that is not a general word of money. The most filled field comes
  first, and at most 3 come back. A field with a tax part in its name drops
  while another one is left. So does a field that the arithmetic marks as
  including GST.
- Who decides, in this order:
  1. An admin's answer of the term question.
  2. A business rule that names the term and one field.
  3. The member's own pick.
  4. Another member's pick, which is the proposed org answer.
  5. The one field that matches.

**The confidence rule.** With nothing that decides, the tool reads the
total of each of the first 2 fields, with the call's filters.

| Case | When | What the chat does |
|---|---|---|
| Clear | One field decides, or the totals are within 5% of each other (`CLOSE_SHARE`), or the member kept the best guess | Answer first, with "How I got this", each filter, and the total of one other field |
| Unsure | The totals differ by more than 5%, and nothing decides | Ask FIRST, one question, with the total of each option |

- On the web the question is a card (`ASK FIRST`). On WhatsApp the gateway
  asks it in numbered text, with each total (`text_asks.with_figures`).
- One question id holds many words, such as "fee" and "fee %". So an answer
  and a pick decide only the word of the question (`terms.same_term`). Another
  word gets no card, and nothing is stored for it. When nothing decides and the
  totals differ, the chat asks in its reply, once in a turn (task 4343).
- The pick goes through `questions.reply_as`. An admin's pick is the org
  answer. Each other member's pick is the member's own preference, and the
  proposed org answer, so the next member is not asked.
- The question carries the totals, so the pick needs no other read.
  WhatsApp answers the pick with its total.
- One question in a turn. A run that asked a question gives the best guess
  for each other word.
- The question lives in the CRM-Q32 store as the kind `term`, with the id
  `term:<Module>:<slug>`. The terms that the chat met, and the admin's
  answers, live in the cursor row `zoho:questions` (no migration).
- The facts provider gives each word as the subject `term:<word>`, and the
  CRM facts block keeps it.

#### 18.16.5 Part 5: the amount pick prefers the field that excludes GST

- `catalogue.amount_evidence_fields` weighs the currency fields filled 50%
  or more that hold no tax part. A total "with tax" stays, so the
  arithmetic can compare it with the amount.
- At each sync, `map_pipeline._ex_gst_amounts` reads the evidence of GST
  (`field_sql.gst_check`) and picks the most filled field that excludes
  GST. It writes the pick with `by: code`, at 0 tokens.
- An admin's amount is never replaced, and a sum of fields stays.
- **The real case.** The approved plan of the incident's org already held
  the fully filled ex-GST amount (version 2, by the AI, 2026-10-18). So the
  sparse sum of the first run came from the model's own field choice and
  filter, and parts 4 and 7 fix it. Part 5 holds the rule for each org.

#### 18.16.6 Part 6: each spelling of a value

- A filter on a text or a select field of a module matches in any case.
- A value keeps the letters and digits of every script, with the combining
  marks that follow them. An emoji selector, an enclosing mark and a mark
  with no letter before it are dropped. A mark is no letter in the 3-letter
  rule. A value with no letter and no digit matches only itself (task 4280, a
  fault that counted every value of another script as one).
- "+" and "#" stay part of a value, each as a word of its own, so "C++" is not
  "C". A minus stays only when it leads a number with no letter or digit
  before it, so "-5" is not "5". A short form never drops "+" or "#", and a
  value with a mark still makes a short form ambiguous. Both sides of the
  filter trim a no-break space (task 4282).
- Postgres lowers and trims the stored value and each counted value. Each
  value is bound as it is and in its Python form, so a value that the answer
  states is a value that the total counts (task 4377).
- The read takes **every** distinct value of the field, because a short form
  is sure only when each value was seen. The guard is `ALIAS_VALUES`
  (100,000). A read that passes it counts the values equal to the asked one,
  and no short form (task 4339).
- `field_sql.text_matches` reads the distinct values of the field, and
  `terms.value_matches` counts each spelling of the value and each short
  form of it.
- A short form counts only when it starts ONE longer value and holds 3
  letters or more. The initials of a value of 2 words or more count too. A
  code of 4 letters or less that a member asks for reads the value that it
  stands for.
- The aggregate gives `matched`, and the tool names each counted value.
- An alias set of 2 values or more is kept as the org's value-alias fact,
  subject `value:<Module>.<key>`, in `zoho:questions`.

#### 18.16.7 Part 7: never a filter that nobody asked for

- `addendum.CRM_FILTER_LINE`: filter only on what the question names, and
  state each filter in "How I got this".
- `crm_tools.filters_line` writes each filter of a module total, with the
  values that each one counted.

#### 18.16.8 Done when

| # | Criterion | Fence (R7) |
|---|---|---|
| 1 | Each channel gets the date line, and the guidance holds the period rule | `test_a_web_turn_carries_the_date_line_last`, `test_a_whatsapp_turn_carries_the_date_line`, `test_the_crm_guidance_holds_the_period_the_filter_and_the_term_lines` |
| 2 | A follow-up card parks the run at once, and a card before an answer waits | `test_ask_questions_parks_a_follow_up_and_waits_on_a_clarify`, `test_an_early_park_ends_the_wait_at_once`, `test_a_refused_early_park_waits_for_the_normal_window` |
| 3 | The run keeps the field list, and the budget stops the reads | `test_a_second_field_list_of_one_module_reads_nothing`, `test_the_ninth_aggregate_answers_the_budget_line`, `test_the_total_budget_stops_every_read` |
| 4 | Unsure: the chat asks first with two totals. A rule: the chat answers first | `test_the_replay_with_no_rule_asks_first_with_the_two_totals` (R8), `test_the_replay_with_the_rule_answers_79_42_lakh_for_sep_2026` (R8), `test_a_member_s_pick_answers_them_and_the_next_member_is_not_asked` (R8) |
| 5 | The amount pick prefers the ex-GST field, and never moves an admin's | `test_the_sync_moves_a_sparse_ai_amount_to_the_ex_gst_field`, `test_the_sync_never_replaces_an_admin_amount`, `test_the_evidence_moves_the_sparse_amount_to_the_ex_gst_field` (R8) |
| 6 | A filter counts each spelling and names them | `test_a_value_counts_its_case_and_its_one_short_form`, `test_a_text_filter_counts_each_spelling_and_seeds_the_alias_fact` (R8) |
| 7 | The tool states each filter | `test_the_filter_line_states_each_filter_and_its_counted_values` |
| 8 | No word of one org in product code | `test_no_added_line_of_product_code_names_a_word_of_one_org`, `test_the_new_product_files_name_no_word_of_one_org` |

The acceptance replay is a fake model's script of 2 CRM calls:
`crm_list_modules`, then `crm_aggregate` with `term`. Its fixture is the
incident's shape with synthetic values, in
`tests/unit/test_crm_answer_consistency_r8.py`.

#### 18.16.9 Verification

- Start a private ladder database, as `engineering_practice.md` §1.1 says.
- `uv run pytest tests/unit/test_crm_answer_consistency.py tests/unit/test_crm_answer_consistency_r8.py -q`,
  with no test skipped.
- `npx tsc --noEmit && npx vitest run src/app/crm` in
  `workbench/control_plane`.

#### 18.16.10 Not done in this batch

- Metorite keeps no zone for an org. Each org reads `Asia/Kolkata`.
- An admin cannot yet edit or remove a value alias.
- The overlay path of a core entity keeps its case-sensitive filter.
- A batch run off `CRM_ANSWER_FIRST_ORGS` opens no holder, so it has no
  read budget.
- No mutation tests and no adversarial review ran, by the owner's
  direction. HANDOFF lists the hardening.

---

### 18.17 The chat reads every module (CRM-Q34, 2026-11-17)

The production log of 2026-11-17 holds 61 `crm_aggregate` calls of one
member. Nine got 422, although the fields existed. The typed total refused
four common query shapes, and it answered one more shape with a silent zero.
No refusal named a step that works. So the model guessed again, spent its
budget, and gave up or answered with another figure.

**Flags on rung 0.** None. Each change turns a refusal or a silent zero into
an answer or better words, and no answer that was right changes. This is the
precedent of CRM-Q25e parts 1 to 4.

#### 18.17.1 Rung 0: one CRM builder, three slices

**CRM-Q34-1 · A number range, and a lookup by the id of a core record.**
Status: built 2026-11-17 on `crm-rung0-mt-c18dfcf9` (task 3693), not merged.

- **Outcome.** A range on a number field of a module answers. A lookup filter
  that carries the Metorite id of a core record counts that record's rows.
- **Scope.**
  - `field.<key>.from` and `.to` on a field of `MEASURE_TYPES` compare the
    guarded number of `_amount` with `>=` and `<=`. Each end is inclusive.
  - A value that is no plain number reads as NULL and matches nothing. A JSON
    number and a plain decimal string are values. `Rs. 0.00`, `NA`, `-`, an
    empty string, null, an object, an array, `1e999` and `12,50` are not.
  - The bound value takes the guard of the equality filter (`_decimal`). A
    `from` past its `to` gives no record, as a date range does.
  - `lookup_targets` and `lookup_ids` also resolve an id whose lookup target
    is a core entity. The table comes from `modules.KNOWN_TARGETS`, the one
    map that `resolve_links` reads, never from the caller. The read names the
    org, and RLS holds the session. It reads `ext_id` by `id`, one read for
    each such filter.
- **Limit.** A Native record has no Zoho id, so its id still matches nothing.
- **Fences.** `tests/unit/test_crm_rung0_r8.py` (dirty values, a core
  contact, an org B contact) and `tests/unit/test_crm_large_reads.py` (the
  core target reads its core table).

**CRM-Q34-2 · The route's refusals name a working field, module or filter.**
Status: built 2026-11-17 on `crm-rung0-mt-c18dfcf9` (task 3694), not merged.

1. `q` on a module total: the route checks it after `module_scope`. Its 422
   names the step `field.<lookup>=<the exact name>` first. Then it names the
   lookup fields of the module, each with its target module, and the text
   fields. Rung 1 makes `q` work.
2. `group_by=status` on a module reads `group_field=@status` when the
   catalogue names a status field. Else its 422 names the select fields.
3. `unknown_field` names the key without `.from` or `.to`. It names at most 3
   close fields of the module, by key or label (`difflib`, cutoff 0.5). When
   the key or label is on another mirrored module of the org, it names at
   most 3 such modules. One read of `crm_field_defs` over the mirrored set,
   on the 422 path only, in `field_sql.py`. Each name is cut to 60
   characters and quoted.
4. A range on a text field is a 422. It names the date and number fields of
   the module, and the filter `field.<key>=<value>`.

- **Fences.** `tests/unit/test_crm_rung0.py` (each refusal, and an AST fence
  on the steps of `aggregate._read`) and `tests/unit/test_crm_rung0_r8.py`
  (the field-home read never names a field of org B).

**CRM-Q34-3 · The tool's text: a zero says it, and a refusal costs no total.**
Status: a second builder takes it, in `crm_tools.py` only.

- A total whose filters matched no record says "No record matches these
  filters". A 422 spends no `AGGREGATE_BUDGET` count. `status=` on a module
  names `field_filters {'@status': <value>}`.

**CRM-Q34-11 · A text field that holds numbers gives a total.**
Status: built 2026-11-18 on `crm-q34-11-mt-37c6f980` (task 3728), no flag.

- **Why.** A member's module `Invoices` keeps a fiber length and a battery
  fee in TEXT fields. The chat said "the field is free text" and gave no
  month totals.
- **The rule: strict, never a guess.** A wrong total that looks right is
  worse than a refusal. A text value is a number only when its whole shape
  is clearly a number. The route counts each other value and names it.
- **Scope.** Module fields of type `text` only. The core custom fields of
  contacts, leads, deals and companies are out of this slice. Nothing
  changes the type in `crm_field_defs`, because the sync owns it.
- **A number** (`field_sql.TEXT_NUMBER_PATTERN`):
  - ASCII digits only. No leading zero, so `0` and `0.5` are numbers and
    `007` is a code.
  - An optional minus, only as the first character and before any
    currency mark. `-₹500` and `-Rs 500` are -500. `Rs-5`, `RS-485`,
    `₹-500` and `- 5` are not numbers, because a code such as `RS-232`
    has that shape.
  - Commas only in a Western (`1,234,567`) or an Indian (`12,34,567`)
    grouping. `1,5`, `12,34` and `1,2,3` are not numbers.
  - An optional `.` and 1 to 30 digits. At most 30 digits before it.
  - One currency mark before or after it (`₹`, `Rs`, `Rs.`, `INR`, in any
    case), or a `%` after it. Outer white space and U+00A0 are trimmed.
  - At most 32 characters. A JSON number stays a number.
- **Not a number.** Ranges, dates, any slash, exponents, `NaN` and
  `Infinity` are not numbers. A unit word (`500 m`), two numbers, brackets
  and a trailing minus are not numbers either. Nor is a digit of another
  script, or a JSON list, object or boolean.
- **No value.** A blank value, `-`, `—`, `NA`, `N/A`, `nil`, `none`,
  `null` in any case, a JSON null and a missing key. Zero is a number.
- **The gate** (`admit_text_numbers`). ONE statement reads three counts
  over the whole module. It counts the numbers, the values with no value,
  and the values that are not numbers. With no number, the read is a 422
  with the three counts. Below half of the filled values, the field is a
  code or free text. Then the 422 also names the most common shapes.
- **The shapes.** The same statement reads the 2 most common shapes of
  the values that are not numbers. A shape keeps the structure only: a
  digit run is `9` and a letter run is `a`. So no stored value leaves the
  database.
- **One scan for every key** (`text_numbers_sql`). The statement reads
  the module once, for all the text keys of the call. A LATERAL VALUES
  list gives one row for each record and key. So a split of three text
  keys detoasts the module once, and not three times.
- **Three places read it.** A measure (`sum`, `avg`, `min`, `max`), a
  split of `fields=` and a `.from` or `.to` range. They use the one
  builder, `_amount`. A text equality filter stays a text filter, in a
  call that also sums the field.
- **What the model reads.** The answer names the three counts and the
  shapes. The answer of a grouped total names them as well, also when no
  matched value is a number. `crm_list_fields` names the use of a text field of a module.
  No tool docstring changed.
- **No flag.** Each call that this changes was a 422 before. A call that
  names no text field sends the same statements, and its answer is the
  same to the byte.
- **Limit.** The count reads each record of the module once more, on each
  call that names a text field. This is one scan, for any number of text
  keys. The statement timeout of the read holds it. Nobody measured it
  yet on a large module.
- **Next (CRM-Q34-11b, planned).** A number with one unit word, then
  negatives in brackets and lakh or crore words, when the data shows them.
- **Fences.** `tests/unit/test_crm_text_numbers.py` is hermetic. It pins
  the SQL of every other field to the byte, the pattern, the gate, the
  equality filter, the wire and the tool text.
  `tests/unit/test_crm_text_numbers_r8.py` runs on Postgres. Its matrix
  reads each raw value back through the route. It also proves a month
  sum against an independent SQL sum, the gate, org B, and a number field
  as before.

**SEM-6 · The scripted replay of the refusal shapes.** Status: built 2026-11-17
(task 3723), no flag, no model. `evals/semantic/` sends the shapes of
CRM-Q34-1 to CRM-Q34-3 to the real routes on a synthetic org, and asks 20 fixed
questions. Its fence is `tests/unit/test_semantic_eval_scripted.py`.

#### 18.17.2 Rung 1

`q` on a module (CRM-Q34-7) is Rung 1, dark behind a new flag. One filter
builder for a module list and a module total (CRM-Q34-4) is Rung 1 too.

**CRM-Q34-7 · `q` finds across a module.**
Status: built dark 2026-11-17 on `crm-q34-7-mt-66a5c0f2` (task 3700), not
merged. Flag `CRM_MODULE_FIND_ORGS`, empty. A flip is `enforcement-flip`.

- **Outcome.** `q` works on `GET /crm/modules/{module}/records`, and on
  `GET /crm/aggregate` with `entity=module:<Name>`. It finds the records
  that hold each word of `q` in the name, a lookup name or a text value.
  Case does not matter.
  The total counts exactly the rows that the list shows for the same `q`.
- **The one predicate.** `field_sql.find_where`. The total (`aggregate._read`)
  and the list (`modules._find_page`) both call it. Each row builds ONE text,
  `concat_ws` of the name and each value, over the detoasted copy
  (`DETOAST_JOIN`). Then `ILIKE ALL` takes one pattern for each word.
- **The fields.** The fields of type `text`, `textarea`, `email`, `phone`,
  `url` and `lookup` in the field definitions of the module, by position. A
  lookup gives the name of an object or a string. A text field gives a
  string, a number or the name of an object. An array and each other value
  give nothing, so the JSON text of a value never matches. At most 40
  fields (`FIND_KEYS_MAX`), because Postgres takes at most 100 arguments in
  one call. A field past the cap is not searched, and the tool text says so.
- **The words.** The words are the ones of `core.search_words`, the splitter
  of the core lists. A word holds a letter or a digit, so `&`, `/` or `-`
  between two words is no word. A `q` with no letter and no digit is no
  `q`. A `q` of more than 8 words is one phrase. A `q` of more than 200
  characters is the 422 of `search_words`, and a NUL is the 422 of
  `refuse_nul`. `%`, `_` and `\` in `q` are literal: `like_pattern` escapes
  them. The core lists do not escape them (`core.search_where`), and this
  slice does not change them.
- **The near pass.** Only when the exact pass counts no row. ONE read takes
  at most 2,000 stored names (`NEAR_NAMES_SCAN`) under the same filters. A
  stored name is the record name or a lookup name. The most frequent come
  first, then the order is by name.
  `acb_common.name_match` scores them in a thread, with the deadline of
  HRD-18b. The words are the ones of `core.near_words`: a `q` of at most 3
  words gets the pass, and each word of 4 letters or more. Such a word also
  matches a row that holds one of its 10 nearest names (`NEAR_SCORE`). A
  name that holds the word itself is no near name. The answer then carries
  `near`: the names it counted. Each list row of the near pass carries `near: true` and its name
  in `matched`.
- **A zero.** When no row matches, the answer carries `nearest`: at most 3
  stored names whose `name_score` against `q` reaches
  `NEAR_CANDIDATE_SIMILARITY`. Each name is one line of at most 60
  characters. The chat tools put each name between double quotes and keep
  an apostrophe, so the next `q` with that name finds the record.
- **Timeout.** The list reads run under the LOCAL statement timeout of the
  total, 10 s, and a cancel is the same 503 `aggregate_timeout`.
- **Visibility.** The reads run in the member's tenant session, so RLS keeps
  them in the org. A module record has no visibility of its own: the CRM
  access rule admits the member to every record of the org, or to none.
- **Flag off.** `q` on a module total is the 422 of CRM-Q34-2, and the list
  matches the record name only, byte for byte.
- **Not in this slice.** `field.<key>` on the module list (CRM-Q34-4 below),
  and an index of the row text (no migration).
- **Fences.** `tests/unit/test_crm_module_find.py` holds the AST fence on
  the one builder, the flag, the caps, the escape and the near bounds.
  `tests/unit/test_crm_module_find_r8.py` proves that the list and the total
  agree and that org B stays out. It also proves that 30,000 rows of 3 KB
  answer inside the 10 s timeout.

**CRM-Q34-4 · One filter builder for a module list and a module total.**
Status: built dark 2026-11-19 on `crm-q34-4-v2-mt-3697` (task 3697), on
main after CRM-Q34-7, and not merged. Flag `CRM_MODULE_FIND_ORGS`.

- **Outcome.** `GET /crm/modules/{module}/records` takes `field.<key>` and its
  `.from` and `.to` ends. A list and a total with the same filters hold the
  same records. The route is the whole slice: the tool is not changed, so it costs no
  token of the Studio budget. The tool arguments are the follow-up
  (CRM-Q34-4c below).
- **One builder.** The list calls `field_sql.module_field_where`. It makes the
  same three calls as the total: `text_matches`, `lookup_ids` and
  `module_where`. `custom.<key>` stays for the UI in this slice. A later slice
  sends it through the same builder.
- **Flag off.** A list with a `field.<key>` is a 422 that names `crm_aggregate`
  with `field_filters`. The list never drops a filter in silence. A list with
  no `field.<key>`, and `custom.<key>`, answer byte for byte as before.
- **Token budget.** The Studio chat at the pack cap fits its found tools in
  30,000 schema tokens. Each CRM tool text counts about three times, because
  the request holds the CRM tools more than once. The texts of `crm_aggregate`
  and `crm_list_module_records` are NOT changed here.
- **Fences.** `tests/unit/test_crm_module_list_filters.py` holds the AST fence
  on the one builder and the tool. `tests/unit/test_crm_module_list_filters_r8.py`
  proves that a list and a total count the same records, that an unknown field
  is a 422 on both, and that org B stays out.
- **CRM-Q34-4c (follow-up row, not built).** `crm_list_module_records` takes
  `field_filters` (sent as `field.<key>`), and `fields`: 1 to 5 distinct keys
  that show each value on each row, cut at 80 characters. `field_filters`
  alone costs about 49 tokens of the Studio budget (room 1186 against main
  1235), and `fields` costs more. The owner choice is to raise
  `FIND_SCHEMA_TOKENS` by about 60. Without that, another tool text must free
  the tokens.

**CRM-Q34-5 · The filter words that a member needs.**
Status: built dark 2026-11-20 on `crm-q34-5-mt-963474b0` (task 3698), not
merged. Flag `CRM_MODULE_FIND_ORGS` (`flags.module_find_allowed`).

- **Outcome.** A module total and a module list take five filter words after
  `field.<key>`. The Rung 4 filter sidebar sends the same words.
  - `.has=<text>`: the value holds the text, in any case.
  - `.starts=<text>`: the value starts with the text.
  - `.not=<value>`: the exact negation of `=`. A record with no value matches.
  - `.in=a,b`: one of the values. Each value matches as `=` matches it.
  - `.empty=true|false`: the field holds no value, or a value.
- **One parser, one builder.** `field_sql.filter_end` parses each word, and it
  also parses `.from` and `.to`. A key of the module wins over a word. So a
  field whose key is `Notes.has` stays that field. `_word_filter` builds each
  clause, and `_filter` calls it. `module_where` serves the total and the
  list, so both count the same records.
- **The query grammar.** `lower_pair` lowers each word to the op of a query
  leaf: `contains`, `starts`, `ne`, `in` and `is_empty`. A lowered leaf builds
  the clause of its word through `_filter`. `starts` is no op of
  `acb_common.studio_query`, and that module did not change. No native query
  leaf takes a word yet (`QUERY_OPS` did not change). `lower_pair` has no
  production caller: only tests call it, until SEM-1b-2.
- **A trap for SEM-1b-2.** `_QUERY_ENDS` maps `ne`, `is_empty`, `contains` and
  `in` to the word ends. The CRM `.not` holds the records with no value, and
  the Studio `ne` does not. When SEM-1b-2 admits a native `ne`, it must not
  reuse the end `.not` without a decision.
- **The matrix.** A text field, a picklist, a lookup and each other type take
  `=` and the five words. A text field takes a range only when it holds
  numbers (CRM-Q34-11).

  | Type | `=` | `.from` `.to` | `.has` `.starts` | `.not` | `.in` | `.empty` |
  |---|---|---|---|---|---|---|
  | number, decimal, currency, percent, a sum | yes | yes | 422 | yes | yes | yes |
  | date, datetime | yes | yes | 422 | yes | yes | yes |
  | boolean | yes | 422 | 422 | yes | 422 | yes |
  | text, select, lookup, multiselect | yes | 422 | yes | yes | yes | yes |

  Each 422 of a word names every word that the field takes.
- **`.has` and `.starts`.** `ILIKE` with `like_pattern`, the escape of the
  module find. So `%`, `_` and `\` are literal. Case folds in the collation of
  the database, as `q` does. Nothing removes an accent. A lookup reads the
  name of its target and never its id. A text field reads a string, a number
  or the name of an object. In a list it reads each string, number and
  object name. A name counts only when it is a JSON string or number
  (`_name_text`), and `q` of CRM-Q34-7 reads the same guarded name. It never
  reads an element that is a list. So the JSON text of
  a value or of an element never matches. The text holds 1 to 200 characters.
- **`.not`.** `NOT coalesce(<the clause of =>, false)`. A text value counts
  its stored variants, as `=` does. A lookup by a Metorite id also matches its
  Zoho id.
- **`.in`.** The grammar of `custom.<key>.in`: `core.in_parts` splits on
  commas, trims each part and drops an empty part. At most 50 values of at
  most 200 characters. More is a 422 before any read. A comma cannot be
  inside a value. `text_matches` reads the stored values of a key once, for
  all the values of an `.in`.
- **`.empty`.** No value is a missing key, a JSON null, a text that trims to
  nothing, or an empty list. This is the one meaning on a text field, also
  when the same call reads the field as numbers. `NA` and `-` are values for
  `.empty`. The words of `NO_VALUE_WORDS` count only for the number read of
  CRM-Q34-11. A number field reads each value that is no plain number as
  empty, through `_amount`. A date that does not exist is a value.
- **The answer.** The answer names the filters that the route read as words
  (`filter_words`, absent with none). `filters_line` says only those in
  words, so a real field `Notes.has` keeps its old text. `.not` reads "is not
  X, or has no value". After a call with a word, the tool says how many
  matching records hold no plain number in the measured field, from `values`
  against `records`. The text of each older
  call does not change. The field search (`FIELDS_SEARCH_HINT`) names the
  words. No tool docstring and no parameter changed, so the Studio room did
  not change.
- **Flag off.** A word is the 422 `unknown_field` of before. Each other call
  builds the SQL of before, to the byte, and its answer is the same.
- **A range on a text field of numbers.** `.from` and `.to` on a CRM-Q34-11
  text field work on the total only. The list never admits text numbers, so
  there the range is the 422 of a text field. This is as before this slice.
- **Limit of the filter line.** `=` writes each counted stored value as it
  is stored, so a newline or a quote in it reaches the line. This is old
  text on main, and a quoted form would change the text of each older call.
  A word quotes each counted value, and it drops each quote of member text.
- **Not in this slice.** The overlay of a core entity (`overlay_where`) and
  `custom.<key>` of the core lists take no word. A native query leaf takes no
  word. This slice adds no index for `.has`, and no migration.
- **Cost.** `.has` reads the one detoasted copy of each row. The box measured
  30,000 rows of 3 KB on 2026-11-20, and the statement ran in 89
  milliseconds. A whole total answered in 0.11 seconds, and a list page in
  0.20 seconds. The timeout of 10 seconds and the paging of 50 groups did not
  change.
- **Fences.** `tests/unit/test_crm_filter_words.py` is hermetic. It holds the
  parser, a key over a word, the matrix and the flag off. It pins the SQL of
  before as hashes from the base commit. It also holds the escape, the limits
  of `.in` and the tool text. `tests/unit/test_crm_filter_words_r8.py` runs on Postgres with hostile
  and dirty values. It proves each word against an independent SQL count, on
  the total and the list. It also proves org B, the flag off and the time
  over 30,000 rows.

**CRM-Q34-10 · Two group fields, and pages of groups.**
Status: built 2026-11-18 on `crm-q34-10-mt-a22ac1fb` (task 3727), not merged.
Dark behind `CRM_MODULE_FIND_ORGS`. No migration.

- **Need.** A member asked for each site by month, over several hundred sites.
  The total took only one field as its group, and it kept only the 50
  largest groups.
- **Outcome.** A module total takes `group_field2`, a second group field. At
  most one of the two fields is a date, and `bucket` goes to it. The route
  pages such groups in SQL with `group_page` and `group_page_size` (1 to
  200, default 50). A total of one field can go past its 50 largest groups
  with `group_page=2` and on. A paged answer gives `group_count`,
  `group_page` and `group_pages`.
- **Scope.**
  - A page of two fields is in the order of the value, largest first, then
    each key. A key ends the order, so two pages never share a group.
  - Page 1 of one field is the answer of today, byte for byte, with one
    exception. On the list, a value group of a module with more than 50
    groups cuts its 50 groups in the order of page 2 (`aggregate.cut_key`),
    so page 2 continues it. With 50 groups or fewer, off the list, on a core
    entity, and for a date group, a split, a key word or `q`, page 1 keeps
    the order of today. When page 1 leaves groups out on the
    list, it carries `next_group_page: 2`. The tool
    then ends its "Other" line with "Ask for page 2 for the next groups." in
    place of "Narrow the filter to see them."
  - Page 2 on of one field takes the order in which page 1 cut its 50
    groups: the value rounded to 2 places, largest first, then the label of
    the group by code point, then the key by code point with a NULL key last
    (`field_sql.one_group_order`). Page 1 breaks a tie the same way
    (`aggregate.cut_key`). So page 2 starts where page 1 stops.
  - A later page of one field holds 50 groups, as page 1 does. Another
    `group_page_size` gives a 422. Two fields take 1 to 200.
  - `total` and `records` stay the answer over every group. A group with no
    value in a field is its own group, with the label "(none)".
  - The filters are the ones of the module total of today, through one
    helper (`aggregate._module_filters`). That covers the filter words of
    CRM-Q34-5 and the `query` of SEM-1b, so a paged answer counts the same
    records. A paged answer carries `filter_words` and `text_numbers` too.
  - A core entity, two date fields, one field twice, a bucket on a value
    field, and a split with two fields each give a 422.
  - Off the list, `group_field2` gives a 422. It names the way without it:
    group by one field, and filter by the other. The route ignores
    `group_page` and `group_page_size`, so every other call gives the answer
    of today. A `group_page` past 1,000,000 gives a 422 on the list.
  - The tool `crm_aggregate` takes `group_field2` and always sends it. It
    sends the page only with `group_field2`, or for page 2 on of one module
    group.
- **Limits.** A page past 1 of one date group gives the answer of page 1
  again. So does a page past 1 with a split, a `group_by` key word or a `q`.
  Those groups cannot continue in the order of the value, and that answer
  says to narrow the filter. A paged answer has no findings of one day. Its
  `other` is None, and its `omitted` counts the groups that are not on the
  page. A `q` filters a two-field
  answer by its exact words, with no near pass. On the list, page 1 of a
  value group of a module with more than 50 groups rounds the exact numeric
  of each group. It rounds
  half away from zero, as page 2 does (`aggregate.cents`). There, two groups whose
  values differ by under half a cent can change places on page 1. So can the
  set of groups at the cut of 50, and `other`. The shown values and the
  total do not change.
- **Fences.** `tests/unit/test_crm_two_group.py` holds each refusal, the SQL
  of one group field, both orders and the tool text.
  `tests/unit/test_crm_two_group_r8.py` checks each group of each page
  against an independent `GROUP BY`. It also checks the list count, org B,
  the base answer byte for byte, the 503, and 30,000 records in 200 groups.
  Through the tool, it checks a split, the near pass of `q`, and a date
  group in time order. It walks 122 tied groups whose names sort the other
  way from their ids.

#### 18.17.3 Rung 2

A rule can name the field that it is about, and the chat then sees the rule
where it reads that field.

**CRM-Q34-8 · A rule that names a field.**
Status: built dark 2026-12-22 (task 3702) on `crm-field-rule-3702`, not merged.
Dark behind `CRM_RULE_FIELDS_ORGS`, empty. A flip is `enforcement-flip`. Tier
HIGH: a migration, a member write and a privacy line. Fences:
`test_crm_rule_fields.py` and `test_crm_rule_fields_r8.py` (R8).

- **Demo.** A member says "Rent Basic Amount is per month" in the chat. The
  card names the field by its label, and the member saves the rule. Then the
  member asks for a total of that field, and the answer shows the rule. A field
  list and a refusal of that field show it too.
- **The problem.** A business rule (CRM-Q33, §18.15) is free text for the whole
  CRM. The chat reads it in the facts, far from the field that it is about. So
  a total of the field can go out without it.
- **The store.** `crm_business_rules` gets two nullable columns:
  `about_entity` and `about_field`. One CHECK holds both or neither. The entity
  is `leads`, `deals`, `contacts`, `organizations` or `module:<ApiName>`. The
  field is the real key, never a label. No foreign key joins them, so a field
  that goes breaks no read.
- **The proposal.** `POST /crm/rules/propose` takes `module` and `field`, both
  or neither. `modules.resolve_module` and `FieldScope.ref` with `by_label`
  find the real names. A core record type reads its custom fields through
  `core_scope`. An unknown name is the 404 or the 422 of today, and the route
  holds nothing. The hold in tenant Redis carries the pair. The confirm reads
  the pair from the hold only, never from the request.
- **The three places.** One reader, `rules.rules_for_fields`, serves each one.
  1. The field list. `GET /crm/fields/{entity}?rules=1` adds `rules` to a field
     that has one. Only the tool asks for it.
  2. The total. `GET /crm/aggregate?rules=1` adds `field_rules` for each field
     that the call names: the measure, a split, a group and a filter. Only the
     tool `crm_aggregate` asks for it. The run of a verified question in the
     chat reads the same route and never asks. The weekly digest calls
     `compute`, which adds no rule. A sandbox script gets none.
  3. A field's refusal, defined below. With `rules=1`, the detail of the 422
     gets the key `field_rules`, outside `message`.
- **A field's refusal.** It is a 422 on a field that resolved to a real key.
  Three refusals are of this kind: `unfit_field`, the refusal of a text field
  that holds no numbers, and `ambiguous_value`. `unknown_field` names no real
  key, so it shows no rule.
- **The text.** Each rule goes through the data fence
  (`tool_refusals.data`), because a member wrote it. One answer shows at most
  10 rules and counts the rest. The rules come after the working step of a
  refusal. A rule never changes a total, and the answer says so.
- **Privacy.** A member reads the org's rules and their own rules, never the
  rule of another member. An admin is no exception. Other people can read a
  chat that is not solo, so there the tool shows the org's rules only
  (`executor.run_is_solo`).
- **The writers.** The admin check of an org rule runs at the proposal and at
  the confirm. The check of the member's own words does not change. `PATCH`
  keeps the pair. The Change history holds the pair, and Undo works for a new
  rule and for a rule of before the migration.
- **Flag off.** Each route answer and each tool answer is byte for byte the
  one of before. The tool sends no `module` and no `field`.
- **Not in this slice.** The settings screen, new arguments of
  `crm_edit_rule` or `crm_list_rules`, the mapping prompts, a new tool, SEM-9
  and a rule that changes a total by itself. The field search does not show a
  rule.
- **Done when.**
  1. With the flag off, each answer is the one of before.
  2. A label stores the real module and key. A call with one of the two, or
     with an unknown field, holds nothing.
  3. After the confirm, the rule shows on that field in the field list, the
     total and the `unfit_field` refusal. It shows on no other field, and not
     on the same key of another module.
  4. The own rule of member A never shows to member B or to an admin. Org B
     never reads a rule of org A.
  5. A member who is no admin gets 403 `rule_admin_only` for an org rule, at
     the proposal and at the confirm.
  6. A hostile rule shows only inside the data fence. A long refusal keeps its
     working step.
  7. The digest, a verified question and a sandbox script carry no rule.
  8. Undo works for a new rule and for an old one.
  9. The migration runs twice, and the INSERT of before still works.
  10. A field that is gone breaks no read.
- **Verify.** Run `bash scripts/dev_db.sh` first.

      uv run pytest tests/unit/test_crm_rule_fields.py
      uv run pytest tests/unit/test_crm_rule_fields_r8.py
      uv run pytest tests/unit/test_tool_schema_diet.py tests/unit/test_flag_reload.py

**CRM-Q34-8a · Not chosen.** The audit of task 3702 named it, and no builder takes it.

## 19. The daily-use UX (2026-10-12)

**Bottom line.** The CRM reads its data correctly, but a sales rep cannot yet
work in it all day. A rep cannot search or page a list. The rest of Metorite
cannot find a CRM record. A card does not say what to do next. Most of the fix
works in Mirror mode, because it reads data or adds data that only Metorite
holds.

**Where this comes from.** A read-only UX audit of `origin/main` `068cbdc29`,
done on 2026-10-12. It compared the CRM with Zoho CRM, Pipedrive, Attio, Close,
HubSpot and folk. The audit note stays outside the repository, because it is a
working note. This section checked each anchor of the audit against the code
again, and §19.1 says where the audit was wrong.

**Paths.** A path that starts with `app/crm/` is under
`workbench/control_plane/src/`. A path that starts with `routes/` or `crm_` is
under `apps/services/gateway/gateway/`.

**Rules for every slice of this section.**

- Each UI slice passes the `visual-review` skill (§8.4): light mode, compact
  density, a changed accent, four widths, and next to Projects.
- Each slice lowers the `conformance.test.ts` baselines that it improves.
- A Projects component moves to `src/components/` before the CRM uses it. No
  app imports from another app.
- No CRM palette, no ⌘K listener, no bell and no assistant rail. AGENTS rule 10
  forbids them, and `src/lib/shell/seams.test.ts` fences it.
- Each new R8 suite sets `pytestmark = _DB_GATE`, as
  `tests/unit/test_crm_related_r8.py:29` does. Without the gate, the suite
  errors in `deploy.yml`, which has no ladder database.

### 19.1 Findings

**F1: No search box.** The URL grammar reads `?q=`
(`app/crm/lib/urlState.ts:175`), and `listQuery` sends it
(`app/crm/lib/filters.ts:93`). But `components/FilterBar.tsx` draws no text box,
so a member can search only through the URL. The gateway matches `?q=` with
ILIKE over `Entity.search` (`routes/crm/core.py:785-788`). A deal matches on
`name` and `next_step` only (`core.py:552`), so it does not match the name of
its company. No entity matches a phone number (`core.py:486`, `506`, `529`).

**F2: No paging.** `listQuery` asks for page 1 of 50 (`filters.ts:83-87`), and
`loadList` replaces the rows (`app/crm/lib/store.ts:334-338`). The footer then
reads "50 of 1500" and gives no way to the next page
(`components/RecordList.tsx:217`). The gateway already takes `page`, and
`page_size` up to 100 (`routes/crm/records.py:96-97`). A board lane stops at 50
cards and says "showing 50" (`components/KanbanBoard.tsx:154`).

**F3: The Deals list hides the stage.** The Deals columns are Deal, Company,
Amount, Closing and Owner (`app/crm/lib/columns.ts:46-61`). The Leads list has
no Status column. `SORTS` holds "Last touched" for each entity
(`filters.ts:205`, `212`, `218`, `223`). No column offers it, so no member can
reach that sort.

**F4: The filter of owners forgets people.** `ownerOptions` builds its list from
the rows on screen (`app/crm/lib/filterBar.ts:37-54`). An owner with no row on
page 1 is not in the list.

**F5: The rest of Metorite cannot see the CRM.** The search of the command bar
has three providers and none for the CRM (`routes/shell/search.py:120-132`).
"Needs you" has four sources and none for the CRM
(`routes/shell/needs.py:405-410`). The CRM has one of the four jobs that §11
names, `new-lead` (`src/lib/shell/registry.ts:130-138`,
`routes/shell/intent.py:118-119`). The `/crm` pane names no `agent`
(`src/lib/nav.ts:336-348`). That field feeds the run badge
(`src/lib/runActivity.ts:24-32`), so a run of `crm-assistant` counts on Chat.

**F6: A card does not say what to do next.** A deal card shows its name,
company, amount, stage age and owner (`components/KanbanBoard.tsx:210-288`). It
shows no next activity and no last touch. The rot colour needs
`max_dwell_days` (`app/crm/lib/board.ts:482-496`). The Zoho sync never writes
that column, and the stage grid is read-only in Mirror mode. So rot never shows
for Fracktal.

**F7: The record page is a list of fields.** The header holds the title, the
entity noun and "Open in Zoho" (`components/RecordSheet.tsx:106-133`). It has no
stage, amount, owner or close date, and no tabs. The timeline draws no due date
for a task, although each activity carries `due_at`
(`routes/crm/activities.py:69`). Three controls are hand-rolled. They are an
`<input>` at `components/FieldsPanel.tsx:346`, a `<textarea>` at
`components/Timeline.tsx:101` and an `<input>` at `Timeline.tsx:112`.

**F8: The raw controls have no fence.** AGENTS rule 3 forbids a hand-rolled
control. `conformance.test.ts` counts `<select>` tags and file inputs, but no
rule counts a plain text `<input>` or a `<textarea>`. So the three controls of
F7 pass today.

**F9: Phone and email are not links.** No CRM file writes a `tel:` link. A
custom email field becomes a `mailto:` link (`app/crm/lib/fields.ts:118-122`).
The fixed `email` field of a lead or a contact stays as plain text.

**F10: Nothing measures progress, and nothing celebrates.** Reports are four
static blocks over a fixed window of 90 days (`routes/crm/reports.py:93`). They
have no period picker, no drill-down and no chart. The CRM has no target, no
win moment and no streak.

**F11: The research changes the brief in three places.**

- **Zoho retired Gamescope on 2021-11-30.** Motivator replaced it, with KPIs,
  targets, games and trophies. So Zoho parity means targets and KPIs, not
  badges.
- **Attio's win celebration is opt-in, for each stage.** A Kanban setting turns
  confetti on for one stage at a time. It is the calmest win pattern that a
  vendor documents, and it is the precedent for CRM-X6.
- **No vendor has activity streaks.** The audit found no streak feature at
  Zoho, Pipedrive, Attio, Close, HubSpot or folk. A streak is our own idea, not
  parity.

**F12: The research behind CRM-X3.** Pipedrive draws the next activity on each
deal card. The colour is red when it is overdue, green for today, grey for
later and yellow for none. Pipedrive also tints a deal red after the idle days
of its stage. CRM-X3 copies the first rule with the colours of the house.
CRM-I1 builds the second rule in Mirror mode (UX-Q5).

**Where the audit was wrong.** The check against the code found five errors.
This section uses the corrected facts.

1. **The assistant dock does not exist.** The audit says that `agent` lets the
   shell dock offer the CRM assistant. The dock is NS-6 slice 6b, and it is not
   built (`src/lib/shell/dockFlag.ts`). Today `agent` drives the run badge only.
2. **A job id has no dot.** The audit names `crm.new_deal`, `crm.log_call` and
   `crm.find_record`. The code names jobs in kebab case (`new-lead`), and the
   CRM-L1 row names `new-deal`, `log-call` and `find-record`. §11 also writes
   `crm.new_lead`, and the code calls that job `new-lead`.
3. **A pane has no `keywords` field.** The audit adds keywords to the `/crm`
   pane. `NavPane` in `src/lib/nav.ts` has no such field. The command bar reads
   the `words` of each job in `src/lib/shell/registry.ts`.
4. **`mailto:` exists in part.** The audit says no CRM field is a mail link. A
   custom email field already is one (F9). Only the fixed fields and `tel:` are
   missing.
5. **CRM-Q5 is built.** The audit makes CRM-X3 wait for CRM-Q5. CRM-Q5 merged on
   2026-10-12. Only the owner's reconnect of Fracktal's Zoho (§12) is open.

### 19.2 The slices

The order is the impact on the day of a Fracktal rep in Mirror mode. One slice
is one PR. S is up to 1 day, M is 2 to 4 days, and L is a week. "Mirror? Y"
means that the slice works in Mirror mode with no write-back (CRM-Z9).

| Id | What the user gets | Gate | Size | Waits for | Mirror? |
|---|---|---|---|---|---|
| **CRM-X1** Find and page | A search box, "Load more", a Stage column, a "Last touched" column, and an owner filter that lists every member | AGENT-SAFE | S | Nothing | Y |
| **CRM-X2** The CRM joins the shell | Cmd-K finds a lead, a deal, a contact or a company. Three new jobs: New deal, Log a call and Find a record. The run badge counts the CRM assistant on the CRM | AGENT-SAFE | M | CRM-X1, because two jobs open its search box | Y |
| **CRM-X3** Next activity on each card | Each card shows its next activity: overdue, today, later or none. An overdue card has a red edge. A deal lane can sort by next activity | AGENT-SAFE | M | Nothing in code. Zoho tasks show after the reconnect of §12 | Y |
| **CRM-X4** Record page v2 | A summary header, four tabs, a timeline filter, task due dates, `j` and `k` through the list, and phone and email links | AGENT-SAFE | M | Nothing | Y |
| **CRM-S1** Follow-ups in the one task store | A follow-up is a `pm_tasks` row with a link to its record. It shows in My Tasks and Calendar, and one tick completes it everywhere | AGENT-SAFE (the §6 row) | L | A shape of the entity link that the owners of the task store agree | Y |
| **CRM-X5** Activities | A rail row with my overdue, today and upcoming activities, each with its record | AGENT-SAFE | M | CRM-S1, for Metorite tasks | Y |
| **CRM-I1** Pipeline health and "Needs you" | A health strip: stale deals, slipped close dates, no next step, no touch in 14 days, closing this month. My stale deals reach "Needs you". An admin sets idle days for each stage in Mirror mode too (UX-Q5) | AGENT-SAFE in the app. A push or a mail waits for UX-Q4 | M | CRM-X3 | Y |
| **CRM-X8** A board you can shape | Card fields, a choice of lane sum, "Load more" in a lane, a lane that folds, and one summary lane for won and lost deals. The choice of lane sum stays open (§21.6) | AGENT-SAFE | M | CRM-Q8 (built) | Y |
| **CRM-U3 and CRM-U4** Fast, and one look | A revisit paints at once. Skeletons, empty states with a way out, the shared lane colours, a flash where a card lands, and undo after a Native move | AGENT-SAFE | M | Nothing | Y |
| **CRM-X0** Setup, connection and start over (owner report, §19.11) | One setup hub. Reconnect keeps the records. A change that needs an empty CRM offers a download, then drops the records | AGENT-SAFE | M | CRM-Q6a | Y |
| **CRM-I2** Targets and the forecast by month | A target for each member, the forecast by month against it, "₹X to go", and a Home card | AGENT-SAFE (UX-Q2 answered) | M to L | Nothing | Y |
| **CRM-X6 and CRM-X7** Win moments and streaks | A calm toast and a flash when a deal is won. A private count of working days with a logged call, meeting or note | AGENT-SAFE (UX-Q1 answered) | S and M | CRM-I2 for "% of target". CRM-S1 or CRM-X5 for the counts | Y |
| **CRM-I3** Deal brief | A "Brief" button that writes 4 to 6 lines about one deal and suggests the next step | OWNER-GATE: UX-Q3 | M | The AI meter (H-171) | Y |
| **CRM-X9** Keyboard | A row cursor with `j` and `k`, Enter to open, keys that compose in the sheet, and a `?` sheet of shortcuts. ✅ Built 2026-12-01 (task 4601): the row cursor, Enter and the `?` sheet. The keys that compose in the sheet stay open | AGENT-SAFE | S to M | CRM-X1, CRM-X4 | Y |
| **CRM-X10** Mobile | One lane at a time with a lane picker, lists as cards on a phone, "Log this call" after a tap to call, and a composer that stays in view | AGENT-SAFE | M | CRM-X4 | Y |
| **CRM-X11** Reports you can click | A period picker, a compare with the period before, charts on `LiveChart`, and a bar that opens the deals behind it | AGENT-SAFE. A scheduled send waits for UX-Q4 | M | CRM-X1 | Y |
| **CRM-Q13** Tags, and Follow | Zoho tags as chips and as a filter. Follow a record, and its changes reach "Needs you" | AGENT-SAFE. A new Zoho scope is an owner act (§12) | M | CRM-I1 | Y |
| **CRM-X12** The CRM in the Email app | A side card for a mail from a known contact: the person, the open deals and the next activity | AGENT-SAFE | M | CRM-X2 | Y to read. "Create lead" is Native only |
| **CRM-X13** Onboarding checklist | After the connect: set idle days, save a view, schedule a follow-up, set targets and try Cmd-K. A progress bar that a member can close | AGENT-SAFE | S | CRM-X3, CRM-S1, CRM-I2 | Y |
| **CRM-I6** Data quality | A score for each entity: no owner, no close date, no contact on a deal, and likely duplicates. Each count opens a list | AGENT-SAFE | S to M | CRM-X1 | Y. The fix happens in Zoho |
| **CRM-I4** Weekly digest | A Monday summary of the pipeline, by email or WhatsApp | OWNER-GATE: UX-Q3 and UX-Q4 | M | CRM-I1, CRM-I2 | Y |
| **CRM-Q6b** Products and Quotes | Rail rows and generic record pages for the mirrored modules | AGENT-SAFE. The new consent is an owner act (§12) | M | CRM-Q6a (§18.7) | Y |
| **CRM-X14** Win likelihood | A score from the stage, the age, the last activity and slipped dates, with its reasons. No model | AGENT-SAFE | M | CRM-X3, CRM-I1 | Y |
| **CRM-Z9** Zoho write-back | A move, an edit or a new record in Metorite writes to Zoho, for an org with the flag on | AGENT-SAFE to build, with the flag off. Turning it on for an org is the owner's act (UX-Q6, §12). Needs its own spec audit before dispatch | L | Its spec audit. The consent note is §19.9 | It is the write-back |

The first 22 rows are the slices of the audit. The owner's answer to UX-Q6
added CRM-Z9.

CRM-X2 builds the job half and the search half of CRM-L1 (§13.6). The needs
half of CRM-L1, with stale deals in "Needs you", belongs to CRM-I1.

### 19.3 The slices that need write-back or Native mode

These slices change records. For Fracktal they wait for CRM-Z9 and its flag
(UX-Q6). For a Native
customer they are the next build after §19.2.

| Slice | What the user gets | Waits for |
|---|---|---|
| Board drag in Mirror mode | Drag a card, and Metorite writes the stage to Zoho | CRM-Z9 |
| Inline edit in lists | Edit a cell, with Tab and Enter to move | CRM-X9, and CRM-Z9 or Native mode |
| Bulk bar (CRM-S4) | Select rows, then change the owner, stage, close date or tag, or delete, with undo | CRM-X9. Move `app/projects/components/BulkBar.tsx` to `src/components/` first |
| Quick add in a lane | "+ Add" at the foot of a lane | Native mode |
| Quick create with lookups | Company and contact pickers on a new deal, "Create another", and a duplicate warning | Built as CRM-U16 (§20.20), except the duplicate warning. That waits for CRM-S5. "Create another" is not built |
| Delete with undo | Delete in the record menu, then an Undo toast | Native mode |
| CSV import (CRM-S3), merge (CRM-S5), field editor (CRM-S6, superseded by CRM-C4), web forms (CRM-S8), field history (CRM-S10) | The §6 rows | Native mode |
| Stage transition forms | The move dialog gains a checklist and optional fields for each transition | Native mode |
| Cadences | Sequences of mail, calls and tasks that stop on a reply | UX-Q4, because a cadence sends mail |

### 19.4 Owner answers and open questions

**Owner answers (2026-10-12, in chat).** These four answers bind. Each one
names the question as the audit asked it.

| Question | Answer | Effect |
|---|---|---|
| **UX-Q1.** Win moments and streaks. Is a win moment on by default? Does the team see a win, or only the owner of the deal? Is a streak private? | **Calm.** The deal owner sees a short toast and a card flash. The team sees a "wins this week" line. A streak is private to its member. No confetti by default | CRM-X6 and CRM-X7 become AGENT-SAFE. The gateway never sends one member's streak to another member. ⚠️ *Amended by D240 (2026-11-30): the streak (CRM-X7) is dropped, and the win moment stays.* |
| **UX-Q2.** Targets. Monthly or quarterly? For each member or each team? Who sets a target, and who sees the progress of the others? | **Monthly, for each member.** An admin sets a monthly ₹ target for each rep. Everyone sees the team total. Each rep sees their own progress | CRM-I2 becomes AGENT-SAFE. Its `crm_targets` row holds one member and one month. The report route gives a rep the team total and their own row only |
| **UX-Q5.** Idle days for each stage in Mirror mode. May an admin set `max_dwell_days` while Zoho owns the stages? | **Yes, as a Metorite-only setting.** The limit lives only in Metorite and never writes to Zoho. A stale deal shows its colour and reaches "Needs you" | CRM-I1 builds it. It unlocks that one column in `components/PipelineSettings.tsx` and in the mirror write guard, and `test_crm_mirror_readonly.py` names the column. No Zoho write path reads it |
| **UX-Q6.** Zoho write-back for Fracktal (CRM-Z9, §12) | **Build it, flag off.** The flag defaults to off. The owner checks write-back on a test deal, then turns it on for Fracktal | CRM-Z9 is AGENT-SAFE to build. Turning the flag on for an org stays the owner's act (§12). The consent note is §19.9. CRM-Z9 needs its own spec audit before dispatch |

**Still open.** An agent builds no OWNER-GATE part of §19.2 before the owner
answers. Each recommendation is the audit's.

1. **UX-Q3. AI credits.** The deal brief (CRM-I3) and the digest (CRM-I4)
   spend credits. Which plan pays for them? *Recommendation:* the audit makes
   none. Q7 (§16) already puts AI insights on credits. The meter (H-171) must
   count each call before either slice ships (§9).
2. **UX-Q4. Anything that reaches a person outside the app.** A mail or a
   WhatsApp digest, a push for a stale deal, a scheduled report, or a cadence.
   *Recommendation:* the "Needs you" feed in the app is passive, and it fits
   CRM-S11, so it needs no decision. Each outward channel waits for the owner.

The reconnect of Fracktal's Zoho is an act, not a question. §12 already holds
it. Zoho tasks reach CRM-X3 and CRM-X5 only after it.

### 19.5 CRM-X1: Find and page (✅ built 2026-10-12)

**Scope.**

1. A search box at the start of the filter bar. It writes `?q=` 300 ms after
   the last key.
2. "Load more" under each list. It adds the next page of the same view.
3. A Stage column on the Deals list, and a Status column on the Leads list.
4. A "Last touched" column on all four lists, with its sort.
5. An owner filter that lists every active member, and each owner that a
   record names.
6. The gateway search matches the company name of a deal, and a phone number.

**Non-goals.**

- "Load more" in a board lane (CRM-X8).
- A filter with more than one value of a picklist (CRM-X8).
- An infinite scroll or a virtual list.
- A search over custom fields.
- A phone search that ignores spaces and dashes. A number matches as the record
  holds it.
- A row cursor (CRM-X9).

**The gateway.**

- `routes/crm/core.py`, `Entity`: add `search_sql: tuple[str, ...] = ()`.
  `list_contract` adds each item to the OR group of the `search` terms
  (`core.py:785-788`). Each item is a constant of this module, never caller
  text.
- DEALS gets one item:
  `company_id IN (SELECT id FROM crm_companies WHERE name ILIKE :q)`. FORCE RLS
  keeps the inner read in the tenant of the session.
- `search` gets wider. CONTACTS adds `phone` and `mobile`. ORGANIZATIONS adds
  `phone`. LEADS adds `phone` and `mobile`.
- DEALS and LEADS project `status_name`, the name of the stage or status.
  DEALS adds `("status_name", "st.name")` to `joined_columns`, and
  `LEFT JOIN crm_deal_statuses st ON st.id = base.status_id` to `join_sql`.
  LEADS gets the same pair on `crm_lead_statuses`.
- `DealModel` and `LeadModel` gain `status_name: str | None = None`. The list,
  the board (`routes/crm/pipeline.py:494-509`) and the CSV
  (`routes/crm/export.py:326`) all read through `project_joined`. So all three
  carry the field.
- `routes/crm/export.py`, `COLUMNS`: the same new columns as `columns.ts`, in
  the same order.

**The route `GET /crm/owners`.** It goes in `routes/crm/records.py`, on the
CRM router, so the kill switch, `feature:crm` and the access rule hold.

```json
{ "owners": [ { "email": "priya@fracktal.in", "name": "Priya", "member": true } ] }
```

- It returns each active member of the tenant from `app_user`, with the
  display name.
- It adds each distinct `lower(owner_email)` of the four CRM tables that no
  member holds, with `name: null` and `member: false`.
- It sorts by name, then by email, and it stops at 500. It runs in one
  `_tenant_session()`.
- **Why a CRM route.** The member list of Chat (`routes/rooms.py:897`) needs
  `feature:chat`. It also cannot list a Zoho owner who is not a member.

**The UI.**

- `components/FilterBar.tsx`: the box is `Input` from
  `src/components/ui/Input.tsx`. Its placeholder word comes from `filterWord()`
  (`src/lib/shell/registry.ts`).
- The box carries `data-page-filter="<entity label>"`. Then `/` focuses it, and
  "Show all in …" in the command bar fills it (`src/lib/shell/pageFilter.ts`).
- `app/crm/lib/store.ts`: `loadList` sets `page: 1`. A new `loadMore` asks for
  `page + 1` with the same `listQuery`. It adds only the rows whose `id` is not
  on screen, through a pure `appendPage` in `app/crm/lib/filters.ts`.
- A change of the view sets the page to 1. An answer for an old view is
  dropped, with the guard that `loadRelated` uses (`store.ts:378-406`).
- `components/RecordList.tsx`: the footer reads "<shown> of <total>". A
  `Button` "Load more" shows while fewer rows show than `total`.
- `app/crm/lib/columns.ts`: Deals add `status_name` ("Stage") after Deal, and
  `last_activity_at` ("Last touched", sort `last_activity_at`) at the end.
  Leads add `status_name` ("Status"). Contacts and Companies add "Last
  touched".
- `RecordList.tsx` draws the stage name with the dot of `statusTone`
  (`app/crm/lib/board.ts:67`). That is the one stage tone of the CRM until
  CRM-U3. It draws "Last touched" with `relativeTime`
  (`src/lib/taskCard.ts:247`).
- `app/crm/lib/filterBar.ts`: `ownerOptions` reads the `GET /crm/owners` list,
  not the rows. It keeps "Anyone", "Me", and a chosen owner that the list does
  not hold. `app/crm/lib/api.ts` adds `listOwners()` through the existing
  proxy `app/api/crm/[...path]`.

**Done when.**

1. `GET /crm/deals?q=<part of a company name>` returns the deals of that
   company.
2. `GET /crm/contacts?q=<digits of a phone>` returns that contact.
3. A search in org B returns none of org A's rows, also through the company
   subquery.
4. Page 2 at `page_size=50` holds rows 51 to 100 in the same order, and no id
   of page 1.
5. `GET /crm/owners` holds each active member and each owner who is not a
   member, for the caller's tenant only. A member that the access rule refuses
   gets 403.
6. `status_name` holds the stage name on deals and leads, in the list, on the
   board and in the CSV.
7. `appendPage` drops a row whose `id` is already on screen.
8. `ownerOptions` lists an owner who holds no row on page 1.
9. The search box writes `?q=` once after a pause of 300 ms, and Back gives the
   last query back. The `visual-review` skill checks it.

**Fences.**

- `tests/unit/test_crm_find_and_page_r8.py`, new, R8: items 1 to 6.
- `tests/unit/test_crm_export.py`, existing: the list and the CSV keep one
  column set, and each exported key is a field of its model.
- `app/crm/components/crmX1.test.ts`, new: items 7 and 8, and the page that
  `listQuery` sends.

**Built as.** The scope and the nine items are built, and each fence went red
first. The review added three rules. A short or empty page ends "Load more"
(`hasMore`), because a sync can move a row between two reads. A write re-reads
as many rows as the list showed, up to 100. A query with 4 digits or more also
matches a phone on its digits alone, through a second bound parameter. The
visual review found one defect: a pause after a space removed the space. The
pure rule is now in `lib/filterBar.ts` (`searchBoxSync`). On Leads, "Last
touched" sits before the converted badge. Two findings stay open. The search
box makes the Closing range wrap at 1440, and a `blue` stage follows the accent
until CRM-U3.

**HRD-18a: names as people say them (✅ built 2026-11-14, task 2997).** The
spec is `chat_failure_modes.md` F1. Production showed the gap on 2026-11-14. A
member asked for the order of "Sharath", and the deal named its contact
«Sharat Satyanarayana». `search_crm("Sharath")` did not find that deal.

- `core.search_where` splits `?q=` into words. Each word must match one search
  column or one related name. The words join by AND, and the columns by OR.
  The phone digits of the whole query stay one more alternative.
- A deal also matches the names of its contacts and of its source lead. The
  source lead converted into the deal, or the deal names it in `lead_id`.
  `Entity.search_sql` is now `Entity.related_search`.
- `core.related_hits` reads the companies, the contacts and the leads once
  for a request, before the list query. The predicate then holds the hits as
  bound `= ANY` values and no sub-select. The count, the page and each lane
  of the board share that one read.
- A `?q=` over 200 characters is a 422 on each reader of the predicate.
- `?near=true` adds a near pass to a list read. The pass runs only when the
  exact read finds no row, on page 1, for 1 to 3 words. It answers 20 rows at
  most, nearest first, and `total` is 20 at most.
- In that pass, a word of 4 to 40 letters can also match nearly. SQL only
  finds candidates: `pg_trgm` `strict_word_similarity` at 0.3, 200 rows of
  each table at most. Then `acb_common.name_match` judges each name, and a
  near name scores 0.6 or more.
- So the CRM search never calls near a name that the people lookups call
  far. «Bharath Shah» is not near "Sharath", and «Sougata Maji» is near
  "Swagata".
- The reverse is not true yet. The CRM pass finds candidates by raw trigrams
  first. So a pair whose raw letters differ a lot (Laxmi and Lakshmi) is near
  in the people lookups and not yet in the CRM search. HRD-18b (task 3226)
  closes that gap, and the cap of 200 candidates in the `also` mode too.
- The command bar and the company search take a query of 300 characters.
  `search_records` cuts it at a word bound to 200 (`core.clip_query`), so
  the CRM is still searched. The 422 of the list routes stays.
- Each row of the near pass carries `near: true`. When no row matches,
  the answer of `search_crm` opens with "No record holds «…». Near spellings:".
- `?near=also` does the same, and it also reads near rows when the exact read
  finds rows. It adds 5 near rows at most that no exact arm holds. `total`
  counts the exact rows only. Only `search_crm` asks for `also`.
- A wrong exact hit must not hide the record that the member means. The
  production case had two exact Sharaths and no «Sharat». So `search_crm`
  lists the exact rows, then the section "Near spellings (may be the person
  you mean):" with each id. A last line tells the model to ask the member
  when the exact rows do not fit.
- Cost: each `search_crm` call of a name runs one more near pass for each
  record type. The seed of the verifier had 2,001 companies, 8,001 contacts,
  5,001 deals and 4,000 leads. On it, the deal pass of `also` took 140 to
  290 ms, against 2.7 to 8.7 s before repair round 2. The plans stay under
  the JIT cost.
- An exact deal read now reads three more tables, once each. On that seed it
  took 40 to 90 ms, against 20 to 28 ms on `origin/main`. The lead and the
  contact reads stay within 20% of `origin/main`.
- The list screen, the export, the aggregate and the board stay exact, and
  they get the word rule too. The command bar and the company search get no
  near pass (HRD-18b). They now match a deal by the names of its contacts
  and of its source lead, as the list does.

Fences: `tests/unit/test_crm_near_search_r8.py` (R8),
`tests/unit/test_crm_near_plan.py` and `tests/unit/test_name_variants.py`.

### 19.6 CRM-X2: The CRM joins the shell (✅ built 2026-10-12)

**Scope.**

1. A `crm` provider for the search of the command bar, in
   `routes/shell/search.py`.
2. Three jobs in both job lists: `new-deal`, `log-call` and `find-record`.
3. `agent: "crm-assistant"` on the `/crm` pane of `src/lib/nav.ts`.
4. An icon for each CRM kind in `FIND_ICONS` (`src/lib/shell/CommandBar.tsx:51`).

**Non-goals.**

- A palette or a ⌘K listener inside the CRM. AGENTS rule 10 forbids it, so
  Cmd-K means the shell's command bar.
- A new key in `SEAM_DEBT`.
- The `crm` provider of "Needs you". Stale deals, my deals and a lapsed consent
  belong to CRM-I1.
- The assistant dock, which is not built (§19.1).
- A search over activities or mail. A job that saves a record.

**The search provider.**

- `PROVIDERS["crm"] = ("crm", "CRM", _crm)`, after the three providers of
  today. `SCOPE_APPS["/crm"] = "crm"`, so the CRM group comes first inside the
  CRM.
- The loop already tests `feature:crm`. `_crm` then applies the two other gates
  of the CRM router, in the order of the router:
  - `crm_org_allowed(user.organization_id)` (`routes/crm/flags.py:76`). When it
    is false, `_crm` returns `[]`.
  - `await require_crm_access(user)` (`routes/crm/access.py:98`). Its 403 is an
    `HTTPException`, and the loop drops the group (`search.py:168-171`).
- `_crm` writes no SQL. It calls a new `search_records(user, q, limit)` in
  `routes/crm/records.py`.
- `search_records` runs `list_contract` and `run_list` for each of the four
  entities, in one `_tenant_session()`. It reads `limit` rows of each, with the
  converted-lead rule of `_list` (`records.py:153-164`).
- It merges the rows by `last_activity_at`, newest first, and returns the
  first `limit` (`PER_APP`, 5).
- ⚠️ `search_records` does not build a `ListParams`. The class declares its
  defaults with `Query(...)`, so a direct call that leaves out an argument
  passes the `Query` object (the same trap as `search.py:79-81`).

| Kind | Title | Hint | Link |
|---|---|---|---|
| `lead` | `lead_name` | "Lead · " and the company, or else the email | `/crm?tab=leads&lead=<id>` |
| `deal` | `name` | "Deal · " and the company | `/crm?tab=deals&deal=<id>` |
| `contact` | first and last name | "Contact · " and the email | `/crm?tab=contacts&contact=<id>` |
| `company` | `name` | "Company · " and the industry | `/crm?tab=organizations&organization=<id>` |

No id reaches the eye of the member. The id travels only inside the link, as
the module note of `search.py` says.

**The jobs.** Each goes into `JOBS` of `src/lib/shell/registry.ts` and of
`routes/shell/intent.py`, with `feature="crm"` and `admin=False`.

| Id | Label | Meaning for the coordinator | Link | Mirror mode |
|---|---|---|---|---|
| `new-deal` | New deal | add a new deal or sales opportunity to the CRM | `/crm?do=new-deal` | The refusal toast of `new-lead` (`app/crm/page.tsx:860-867`) |
| `log-call` | Log a call | log a phone call with a lead, a contact or a customer in the CRM | `/crm?do=log-call` | Works, because a call is Metorite-only data |
| `find-record` | Find a record | find a lead, a deal, a contact or a company in the CRM | `/crm?do=find-record` | Works |

- `new-deal` opens `QuickCreateModal` for a deal, as `new-lead` does for a
  lead.
- `log-call` with an open record opens the Timeline of that record, with the
  composer set to Call.
- `log-call` with no open record opens the Deals list. It focuses the search
  box of CRM-X1, and it shows the hint "Open the record to log the call on".
- `find-record` opens the list of the current entity and focuses the search
  box.
- `app/crm/page.tsx` mounts one `ShellJob` for each job, beside the two
  `new-lead` mounts (`page.tsx:860`, `page.tsx:1045`). A job saves nothing.

**Done when.**

1. A member with the CRM types part of a deal name. The answer holds a CRM
   group with that deal, and its link opens the record sheet.
2. A member without `feature:crm` gets no CRM group, and `search_records` is
   not called.
3. A member of an org outside `CRM_ORGS` gets no CRM group.
4. A member that the access rule refuses gets no CRM group.
5. A member of org B never gets a record of org A.
6. With `scope=/crm`, the CRM group comes first.
7. A converted lead does not show, as on the Leads list.
8. When the CRM provider fails or runs out of time, the other groups still
   answer.
9. The three jobs are in both lists. `TestOneJobList` and
   `test_auth_me_shell.py` pass.
10. `appForAgent("crm-assistant")` returns `/crm`.
11. `seams.test.ts` passes, and `SEAM_DEBT` has no new key.

**Fences.**

- `tests/unit/test_shell_search.py`, existing, wider: items 2, 3, 4, 6 and 8,
  with the fakes of the file.
- `tests/unit/test_shell_search_crm_r8.py`, new, R8: items 1, 5 and 7, on the
  pattern of `test_shell_search_email_r8.py`.
- `tests/unit/test_shell_intent.py::TestOneJobList` and
  `tests/unit/test_auth_me_shell.py`, existing: item 9.
- `src/lib/runActivity.test.ts`, existing: the table gains
  `["crm-assistant", "/crm"]` (item 10).
- `src/lib/shell/seams.test.ts`, existing: item 11.

**Built as.** The scope and the eleven items are built. Each new fence went
red first, or a mutation of the code made it red. The R8 suite also proves
item 4 on a real database, and the sort and the merge of the §19.10 notes.
`app/crm/components/crmX2.test.ts` holds the browser half. The slice adds no
migration.

Four rules came from the build.

- `core.run_list` takes `rows_only`. It skips the count, the provider link and
  the next activity, and `search_records` uses it.
- The bar puts `/crm?do=<job>` in place of the whole query. So the page keeps
  the view from before the job link, and `log-call` reads the open record
  from it.
- The jobs change the address with `history.replaceState`, as
  `shell/doJob.tsx` does. No new `router.push` is in `app/crm/`.
- The command bar gives focus back to `<main>` when it closes. So the page
  waits until no dialog is open, and then it focuses the search box
  (`lib/shellJobs.ts`, `afterDialogsClose`).

The hint of `log-call` is one line above the Deals list, because the toast
has no neutral kind. The gate mounts the four jobs from one list, so each job
says why the CRM does not open. `agent: "crm-assistant"` feeds the run badge
only, because the assistant dock (NS-6 slice 6b) is not built. One finding
stays open: "Show all in …" of the shell loses its focus to `<main>` in the
same way.

### 19.7 CRM-X3: Next activity on each card (✅ built 2026-10-12)

**Scope.**

1. Each deal and each lead that a list or a board reads carries
   `next_activity`.
2. Each deal card and each lead card shows one chip: overdue, today, later or
   none.
3. An overdue card has a red left edge, from the shared status colours.
4. A deal lane sorts by stage age, as today, or by next activity.

**Non-goals.** Idle days in Mirror mode (CRM-I1 builds them, UX-Q5). A card tint for rot, and the
move to `TaskCardShell` (CRM-U3). Follow-ups in `pm_tasks` (CRM-S1 extends the
same function). A sort of a lead lane (CRM-X8). A "Next activity" column in a
list.

**What counts as the next activity.** One rule, held in one SQL constant,
`NEXT_ACTIVITY_SQL`, in `routes/crm/core.py`:

- A row of `crm_activities` on the record, through the column that
  `Entity.activity_column` names (`deal_id` or `lead_id`).
- `completed_at IS NULL`.
- Either `type = 'task' AND due_at IS NOT NULL`, or
  `type IN ('call', 'meeting') AND occurred_at > now()`.
- The next activity is the row with the smallest
  `COALESCE(due_at, occurred_at)`. A tie goes to the smaller `id`.

An open task with no due date does not count. A past call or meeting is
history, not a next step.

**Zoho tasks and native tasks count alike.** CRM-Q5 writes a Zoho task as a
`crm_activities` row with `type='task'` and `due_at` from `Due_Date`
(`crm_sources/zoho/mapping.py:388-399`). The composer writes a native task with
the same two columns. So the rule has no branch on `ext_source`. A Zoho task
that Zoho marks Completed has `completed_at`, so it drops out. A Zoho meeting
counts when its `Start_DateTime` is in the future (`mapping.py:402-406`).

**One query, not one for each card.** `attach_next_activity(db, entity, rows)`
goes in `routes/crm/core.py`, beside `attach_ext_urls`. For deals and leads it
runs this one statement for all the rows it gets:

```sql
SELECT DISTINCT ON (a.deal_id)
       a.deal_id AS record_id, a.id, a.type, a.subject,
       COALESCE(a.due_at, a.occurred_at) AS at,
       (a.type = 'task') AS all_day
  FROM crm_activities a
 WHERE a.deal_id = ANY(CAST(:ids AS uuid[]))
   AND <NEXT_ACTIVITY_SQL>
 ORDER BY a.deal_id, COALESCE(a.due_at, a.occurred_at), a.id
```

- The column comes from `Entity.activity_column`, never from caller text. The
  index `idx_crm_activities_deal_id_created_at` serves `deal_id = ANY`
  (`infra/postgres/144_crm.sql:442-445`). The lead index is the next one.
- Each row gets `next_activity`: `{id, type, subject, at, all_day}`, or `null`.
  Contacts and companies get nothing.
- `run_list` (`core.py:1091-1106`) calls it for deals and leads, after
  `attach_ext_urls`. The Leads board reads one list for each status
  (`store.ts:262-284`), so it costs one more statement for each lane, never
  for each card.
- `get_pipeline` (`routes/crm/pipeline.py:409`) collects the card ids of every
  lane and calls it once, after the lane loop. So a read of the board adds one
  statement, whatever the count of lanes and cards.
- The CSV export does not call it.

**The lane sort.** `GET /crm/pipeline` takes `card_sort`:

| Value | Order of the cards in a lane |
|---|---|
| `stage_age` (the default) | `status_changed_at DESC NULLS LAST, id DESC`, as today |
| `next_activity` | The soonest next activity first, then the cards with none |

- Any other value gives 422.
- For `next_activity`, the lane read selects the smallest `at` of the rule as
  `next_at`, and orders by `next_at ASC NULLS LAST, id DESC`. The outer order
  of `project_joined` uses `base.next_at`.
- The count, the amount and the weighted sum of a lane do not change.
- The UI keeps the choice for each member in local storage, with the key shape
  of `app/crm/lib/emptyStages.ts`.

**The chip.** A pure `nextActivityChip(next, laneType, now)` in a new
`app/crm/lib/nextActivity.ts` returns a `MetaChip` (`src/lib/taskCard.ts:50`).

| State | When | `MetaTone` | Text |
|---|---|---|---|
| Overdue | A task whose due day is before today | `danger` | "Overdue" and the days late |
| Today | A task due today, or a call or meeting today | `accent` | "Today" and the subject |
| Later | After today | `muted` | The short date and the subject |
| None | `next_activity` is null | `warning` | "No next step" |

- A card in a `won` or `lost` lane shows no chip.
- **The day rule.** A task's `due_at` holds a date at 00:00 UTC. The Zoho sync
  (`mapping.py:397`) and the composer (`Timeline.tsx:75`) both write it so. So
  for `all_day`, the rule compares the UTC date of `at` with the local date of
  the member. For a call or a meeting, it compares local dates.
- The day rule is one function, `dueDay(at, allDay, now)`, in
  `app/crm/lib/format.ts`. The first of CRM-X3 and CRM-X4 to merge adds it,
  and the other imports it.
- `components/KanbanBoard.tsx` draws the chip with `TaskMeta`
  (`src/components/TaskMeta.tsx:128`).
- An overdue card adds `border-l-2` and `accentForHue("red").bar`
  (`src/lib/statusAccent.ts:291`). The CRM adds no class map of its own
  (`sharedTaskUi.test.ts`).

**Done when.**

1. A deal has an open task due yesterday, one due tomorrow and a completed
   task. It gets the task due yesterday.
2. A future meeting before every task due date wins. A past meeting does not
   count.
3. A Zoho task (`ext_source='zoho'`) and a native task both count, and the code
   has no branch on the source.
4. A deal with only an undated task gets `null`.
5. One `GET /crm/pipeline` over 3 lanes and 40 cards issues one statement that
   reads `crm_activities`. A statement listener on the test engine counts it.
6. `card_sort=next_activity` orders a lane soonest first, then the cards with
   none. An unknown `card_sort` gives 422. The lane totals do not change.
7. The rows of `GET /crm/leads` carry `next_activity`, through `lead_id`.
8. An activity of org B never sets the `next_activity` of an org A record.
9. `nextActivityChip` gives each of the four states. A task due today reads
   "Today", not "Overdue", for a member in UTC+05:30. A card in a won lane gets
   no chip.

**Fences.**

- `tests/unit/test_crm_next_activity_r8.py`, new, R8: items 1 to 8.
- `app/crm/lib/nextActivity.test.ts`, new: item 9.
- `src/lib/sharedTaskUi.test.ts`, existing: no new tone map in `app/crm/`.
- `tests/unit/test_crm_mirror_readonly.py`, existing: the slice writes
  nothing.

### 19.8 CRM-X4: Record page v2 (✅ built 2026-10-12)

**Scope.**

1. **A summary header** under the title, from the record that the sheet holds:
   - Deal: the stage (`StatusPill`), the amount, the owner and the close date.
   - Lead: the status (`StatusPill`), the company and the owner.
   - Contact: the title, the company, the email and the phone.
   - Company: the industry, the phone and the owner.
2. **Four tabs**, drawn with `Tabs` (`src/components/Tabs.tsx:84`,
   `chrome="inline"`):
   - **Overview**: the fixed fields of `FieldsPanel`, the status pill, the
     lead's Convert, and the next 3 open activities from the timeline.
   - **Timeline**: the composer and the stream.
   - **Related**: the contacts of a deal with their roles, and the lists of
     `RelatedLists`. A lead has no Related tab.
   - **Fields**: the custom fields of `crm_field_defs`.
   - `?rtab=` holds the tab. An unknown value opens Overview.
3. **A timeline filter**: All, Notes, Calls, Meetings, Tasks, Emails and Stage
   changes. A pure `filterTimeline(entries, kind)` in `app/crm/lib/timeline.ts`
   works on the entries that the sheet holds, through `timelineBranch`.
4. **Task due dates.** A task shows its due date. An open task due before
   today shows an "Overdue" chip with the tone `danger`, through `dueDay`
   (§19.7).
5. **`j` and `k`.** `j` opens the next record of the list that the member came
   from, and `k` the one before.
   - The order is the rows of the list on screen, or the cards of the lane on
     a board.
   - A pure `neighbour(ids, id, step)` in a new `app/crm/lib/recordNav.ts`
     finds the id. At either end it gives `null`, and the key does nothing.
   - The keys do nothing while `isTypingTarget` is true
     (`src/lib/keyboard.ts:24`).
   - The step replaces the sheet parameter (`router.replace`), so Back closes
     the sheet.
   - The header shows "3 of 50" and two arrow `Button`s for a mouse and a
     touch.
   - A record opened from a link, from Cmd-K or from a related list has no list
     behind it. Then the keys do nothing, and the arrows do not show.
6. **`tel:` and `mailto:` links.**
   - `formatField` in `app/crm/lib/fields.ts` gains a `tel` kind for the type
     `phone`.
   - The `href` keeps only digits and a leading `+`. A value with fewer than 6
     digits stays text.
   - The fixed `email`, `phone` and `mobile` fields of `FieldsPanel` use the
     same rules, with the `isEmail` guard for `mailto:`.
   - `components/FieldValue.tsx` draws the new kind.
7. **No raw control.** These three controls go onto the primitives of
   `src/components/ui/Input.tsx` (design rule 3):
   - `FieldsPanel.tsx:346` becomes `Input` (`Input.tsx:96`).
   - `Timeline.tsx:101` becomes `Textarea` (`Input.tsx:152`).
   - `Timeline.tsx:112` becomes `Input` with `type="date"`.

**Non-goals.**

- A docked panel in place of the drawer (§8.1). ⚠️ D181 reversed this on 2026-11-06: `one_record_card.md`. The sheet stays a `Modal` with
  `end`, and `sheet` on a phone.
- The Tasks tab of §8.1. This slice ships a Fields tab in its place. The Tasks
  tab comes with CRM-S1 and CRM-X5, when tasks live in `pm_tasks`.
- Ctrl+Enter in the composer, the edit or delete of a note, and the keys that
  compose (CRM-X9).
- Days in stage and the next activity in the header (later, on the data of
  CRM-X3).
- Field history (CRM-S10), the deal brief (CRM-I3), and `j` and `k` in a list
  (CRM-X9).

**Files and seams.** No gateway change, so no R8 suite.

- `app/crm/components/RecordSheet.tsx`, `FieldsPanel.tsx`, `Timeline.tsx`,
  `RelatedLists.tsx` and `FieldValue.tsx`.
- `app/crm/lib/timeline.ts` (`filterTimeline`), `fields.ts` (`tel`),
  `urlState.ts` (`rtab`), `format.ts` (`dueDay`), and the new `recordNav.ts`.
- `app/crm/page.tsx` passes the order of the list and the step handler to the
  sheet.
- Shared parts it uses and does not change: `src/components/Tabs.tsx`,
  `src/components/ui/Input.tsx`, `src/components/ui/Button.tsx` and
  `src/lib/keyboard.ts`.

**Done when.**

1. No file under `app/crm/` holds a raw `<input`, `<textarea` or `<select`
   tag, except a hidden file input.
2. `?rtab=timeline` opens the Timeline tab, and an unknown value opens
   Overview. A lead shows no Related tab.
3. `filterTimeline` keeps only the chosen kind. "All" keeps every entry, an
   entry of an unknown kind too.
4. A task shows its due date. An open task due before today shows "Overdue". A
   task due today does not, for a member in UTC+05:30.
5. `neighbour` gives the next id and the id before. It gives `null` at each
   end and for an id that the list does not hold.
6. `formatField` gives `tel:` for a phone with 6 digits or more, and the
   `href` holds only digits and `+`. A shorter value stays as text. A fixed
   email field gives `mailto:` only when `isEmail` passes.
7. In Mirror mode the header and the tabs show, and the fields stay locked.
8. The `visual-review` skill passes (§8.4), also next to the task panel of
   Projects.

**Fences.**

- `app/crm/components/crmX4.test.ts`, new: items 1 and 6.
- `app/crm/lib/recordNav.test.ts`, new: item 5.
- `app/crm/lib/timeline.test.ts`, existing, wider: item 3.
- `app/crm/lib/urlState.test.ts`, existing, wider: item 2.
- `app/crm/lib/format.test.ts`, existing, wider: item 4.
- `src/lib/theme/conformance.test.ts`, existing: the CRM baselines go down only.

### 19.9 CRM-Z9: the write consent (a contract note)

This is a note, not the contract. CRM-Z9 needs its own spec audit before
dispatch. That audit also decides the write path: Zoho's MCP (§7.2), or the
old writer in `apps/services/ingestion/ingestion/sources/zoho/writer.py`
(§13.7).

**The problem.** Write-back needs Zoho WRITE scopes, in the form
`ZohoCRM.modules.<module>.UPDATE` and `ZohoCRM.modules.<module>.CREATE`. One
consent serves every org today. If CRM-Z9 adds the write scopes to it, Zoho
asks every org for write access, also with the flag off. That is wrong.

**The seam today.** `ZOHO_READ_SCOPES` (`routes/crm/connection.py:98-115`) is
the one scope list. It reaches Zoho at three points:

- `start_zoho_connection` passes it to `source.consent_url`
  (`connection.py:312`, `crm_sources/zoho/auth.py:171`).
- `zoho_callback` passes it to `source.finish_consent` (`connection.py:354`).
- `zoho_callback` stores it as the granted list through `store.save_credential`
  (`connection.py:365`).

The signed state has the purpose `crm.zoho.connect` (`connection.py:85`), and
it names no scope.

**The rule for CRM-Z9.**

1. A new flag in `routes/crm/flags.py` names the orgs with write-back on. It
   has the grammar of `CRM_MIRROR_ORGS`, and an empty list allows no org. It
   ships empty.
2. The read consent does not change. `ZOHO_READ_SCOPES` gets no WRITE scope.
3. A second consent step asks for the write scopes. It is a separate admin
   route beside `start_zoho_connection`. It gives 404 for an org that the flag
   does not allow.
4. The second step asks for `ZOHO_READ_SCOPES` and the write scopes together.
   A Zoho token holds only the scopes of its own consent.
5. The step signs its state with a purpose of its own. The callback picks the
   scope list from that purpose, never from the request.
6. `store.save_credential` records the scopes that the consent granted. The
   writer refuses a write when the stored scopes do not hold the WRITE scope of
   that module.
7. The flag gates every write. With the flag off, the stored write scopes do
   nothing.

⚠️ Before the build, check each WRITE scope name against Zoho's published
scope list. Zoho refuses the whole consent for one unknown scope (§18.7).

### 19.10 Audit notes for CRM-X1 to CRM-X4 (2026-10-12)

The spec audit of 2026-10-12 gave GO-NARROWED to the four slices. These notes
bind. Where a note and §19.5 to §19.8 disagree, the note wins.

**CRM-X1.**

- The search box shows on the list layout only. `get_pipeline` takes no `q`,
  so a board would ignore the box.
- Done-when 2 reads: `GET /crm/contacts?q=<part of the phone as the record
  holds it>` returns that contact.
- The deals search adds `company_id IN (SELECT c.id FROM crm_companies c WHERE
  c.name ILIKE :q)`.
- `GET /crm/owners` reads `app_user` where `COALESCE(status, 'active') =
  'active'`, as `_directory` in `rooms.py` does. It returns `email`, `name` and
  `member` only.

**CRM-X2.** Build it after CRM-X1 merges.

- Each read of `search_records` passes `sort="last_activity_at"`. The default
  sort of leads is `created_at`.
- `search_records` does not call `attach_next_activity`, because the search
  has a budget of 1.5 seconds.
- `log-call` with no open record opens `/crm?tab=deals&layout=list`. Deals
  open as a board, and a board has no search box.

**CRM-X3.** The scope is items 1 to 4. Idle days and the tint for rot belong
to CRM-I1.

- The slice needs no migration. `idx_crm_activities_deal_id_created_at` and
  `idx_crm_activities_lead_id_created_at` (`144_crm.sql`) serve the query.
- Done-when 5 reads: one `GET /crm/pipeline` with the default `card_sort`, over
  3 lanes and 40 cards, issues one statement for the next activities.
- With `card_sort=next_activity`, each lane read also reads `crm_activities`.
  Done-when 5 does not count that read.

**CRM-X4.** The scope is items 1 to 7.

- `fields.ts` exports `isEmail`. Today it is private.
- The `j` and `k` handler checks that no modifier is down (`!e.metaKey &&
  !e.ctrlKey`). `seams.test.ts` is a fence of this slice, because its `cmdk`
  pattern can match a bare `k` handler.
- `crmX4.test.ts` also covers item 7.
- Exactly three raw controls are in `app/crm/` today: `FieldsPanel.tsx` (one)
  and `Timeline.tsx` (two). The slice replaces all three.

**Order.** CRM-X1, CRM-X3 and CRM-X4 run in parallel. CRM-X2 follows CRM-X1.
None of the four needs a migration.

### 19.11 CRM-X0: Setup, connection and start over (owner report, 2026-10-12) (✅ built 2026-10-12)

**The report.** The owner connected Zoho, disconnected it, and then tried to
sync again. The CRM showed "This CRM has records, so its setup cannot change.
Remove the records first." The owner found no way forward. The owner asked
for three things:

1. A change of setup that needs an empty CRM drops all the CRM records
   automatically.
2. Before the drop, the CRM offers to save a copy of the records.
3. The setup, connect, disconnect and reconnect workflows are easy to find
   and easy to follow.

**What production showed (Fracktal, 2026-10-12 09:40 UTC).** `crm_settings.mode`
was still `mirror`. The Zoho connection was `disconnected`. The CRM held 547
deals, and every record came from Zoho (`ext_source = 'zoho'`). A plain
reconnect needs no reset, because the sync matches each record by its Zoho
id. But the page put "Change setup" next to the disconnected connection, and
that route (U5b) refuses a CRM with records.

**Gate.** AGENT-SAFE. The owner asked for the drop in chat. The admin does
each drop in the UI. An agent never drops the records of a live org.

**Waits for.** CRM-Q6a (PR #900) merged, because both edit
`routes/crm/settings.py` (`_RESET_DELETES`).

**Scope.**

1. **One setup hub.** The first card of CRM settings is "Setup". It shows
   the mode, the connection status, the last sync, and the record counts.
   It offers only the actions that fit the state:

   | State | Main action | Other actions |
   |---|---|---|
   | No mode | Choose: Connect Zoho, or Use Metorite | None |
   | Mirror, connected | Sync now | Disconnect. Switch to Metorite, start empty. Start over |
   | Mirror, disconnected or needs a reconnect | Reconnect Zoho (keeps the records) | Switch to Metorite, start empty. Start over |
   | Native | None | Connect Zoho. Start over |

   The mirror banner and the title-bar line link to this card. No other
   card offers "Change setup". *Amended 2026-10-29 (D133):* the label was
   "Switch to Metorite". When the org is on `CRM_CUTOVER_ORGS`, the cutover
   card under the hub shows this switch with the CRM-Z10b switch. The hub
   then leaves it out (§3.4).

2. **Reconnect keeps the records.** A reconnect to the SAME Zoho org resumes
   the sync with the records in place. The callback compares the Zoho org id
   of the new token with the one in the latest source profile.

3. **A different Zoho org needs an empty CRM.** If the org id differs, the
   callback stores the connection as `needs_reset` and does not sync. The
   hub then opens the start-over dialog of item 5 for that change. Records of
   two Zoho accounts never mix.

4. **Download a copy.** `GET /crm/export/all.zip` returns one ZIP. It holds
   one CSV for each entity. The entities are leads, contacts, companies,
   deals, activities, and the generic module records of CRM-Q6a. It reuses the CSV writer of
   `routes/crm/export.py`. It has no row cap. An admin calls it, and the CRM
   access rule applies. It streams, so a large CRM does not fill memory.
   An org with quotes also gets their two files (`crm_complete.md` §16 10g).

5. **The start-over dialog.** Each change that needs an empty CRM opens it.
   These changes are Switch to Metorite, start empty, Connect Zoho from
   Native mode, Start over, and a different Zoho org.
   - Step 1 shows the counts for each entity, and says that the change
     removes them.
   - Step 2 offers "Download a copy" (item 4). The dialog marks it as done
     when the download starts.
   - Step 3 asks the admin to type `DELETE` to confirm. The button reads
     "Remove N records and continue".
   - The dialog uses `Modal` and the shared primitives.

6. **The reset route.** `POST /crm/reset` with
   `{"confirm": "DELETE", "then": "none" | "native" | "mirror"}`.
   - Only an admin calls it. Any other `confirm` gives 422.
   - In one transaction in the tenant session, it deletes every CRM record
     of the org. That covers the record tables, `crm_deal_contacts`,
     `crm_module_records`, `crm_field_defs`, the sync cursors, the pipelines
     and their stages, the deal statuses, the lead statuses and the lost
     reasons. It keeps `crm_settings` (the access rule), `crm_views`, and
     `crm_sync_runs` (the history).
   - It disconnects Zoho through the ONE disconnect logic
     (`connection.disconnect_zoho`), so a revoke at Zoho also happens.
   - It sets `mode` from `then`. `then = "native"` seeds the Native stages,
     as the first-open choice does today. `then = "mirror"` leaves the mode
     empty and starts the Zoho consent.
   - The reset writes through a new fenced door,
     `reset_crm_from_admin`, in `routes/crm/core.py`. Its name joins `NAMES`
     in `tests/unit/test_crm_upsert_from_source_fence.py`, because it
     bypasses the Mirror write guard. Only `routes/crm/settings.py` may call
     it.
   - It writes one audit line with the admin, the time and the counts.
   - The sync of the org stops before the delete, and it does not start
     again until a new connection.
   - **The lock order (tasks 7428 and 7491).** It locks the connect lock, then
     the row of `crm_settings`, then the tables. An action that locks a CRM
     row and then writes another one takes the settings row `FOR SHARE`
     first. These are a tag write, a restore, a merge and its Undo, and each
     write of an import with its clean-up. `core.load_row(lock=True)` does it
     for each action that reads one row for its write, and the erase of the
     bin does it too (task 7554). Without it, the two can stop each
     other (40P01). Fence: `test_crm_reset_locks_r8.py`. **One limit:** an
     organization with no `crm_settings` row has no such lock. Then Postgres can stop one of the two. The start over
     answers 409 `crm_changed` and nothing goes, or the other action fails and
     its write rolls back.

7. **Words.** The hub and the dialog say what each action does in one
   sentence. "Disconnect" says that the records stay, and that they stop
   updating. "Start over" says that every record goes.

**Non-goals.**

- Keeping Zoho records as Metorite records on a switch to Native mode. That
  is a later slice, because it converts mirrored rows to native rows.
- Undo of a reset. The download is the copy.

**Done when.**

1. An R8 test starts with a Mirror org that holds records. An admin calls
   `POST /crm/reset`. The call removes every listed row of that org. It
   leaves org B unchanged. It keeps `crm_settings` and the run history.
2. A member who is not an admin gets 403. A wrong `confirm` gives 422.
3. A reconnect to the same Zoho org keeps the 547-shaped record set and
   resumes the sync. A reconnect to a different Zoho org gives
   `needs_reset`, and writes no record.
4. `GET /crm/export/all.zip` holds one CSV for each entity, with every row.
   Org B's rows never appear.
5. A vitest shows the hub's actions for each state in the table of item 1.
   It also shows that only the hub offers a change of setup.
6. A vitest walks the dialog: counts, download, typed confirm, then the
   call.
7. The fence test refuses a call to `reset_crm_from_admin` from any file
   other than `routes/crm/settings.py`.

**Fences.** `tests/unit/test_crm_reset_r8.py` (R8, `_DB_GATE`),
`tests/unit/test_crm_upsert_from_source_fence.py`, and
`src/app/crm/components/crmX0.test.ts`.

---

## 20. CRM configuration and AI reach (2026-10-12)

**Bottom line.** Seven slices answer the owner's eight points of 2026-10-12.
They are CRM-C1 to CRM-C7. C4 has four parts: C4a, C4p, C4b and C4c. Dispatch
C7, C2 and C3 first, in parallel. §20.3 gives the order of the rest. Only
C5 writes to a third party, and only the owner turns it on for an org.

| Owner's point (2026-10-12) | The slice that answers it |
|---|---|
| 1. Settings is one wall of cards | **CRM-C1** Settings sections in the rail |
| 2. Stage order and probability, and the lead sequence | **CRM-C3** Stages and statuses you can shape |
| 3. Fields for Deals and Leads, synced to Zoho | **CRM-C4** Field studio, and **CRM-C5** the Zoho write |
| 4. A sound system of fields and mappings | **CRM-C4** and **CRM-C6** Field mapping |
| 5. One Kanban board, with a stage colour that shows properly | **CRM-C2** One board |
| 6. Any agent can work on the CRM data | **CRM-C7** AI reach |
| 7. Remove `agent-sales-assistant` | **CRM-C7** item 7 |
| 8. What the CRM still lacks | §20.11. No contract |

The ids CRM-C1 to CRM-C7 were free. No `CRM-C<n>` id was in this spec or in
`work_plan.md` on 2026-10-12. The owner answers of §19.4 bind here too.
"Build it, flag off" covers the Zoho write of C5. "Metorite-only setting
(idle days)" sets the pattern of the C3 overlay.

### 20.1 Measured state (2026-10-12, at `144dc0d1f`)

Frontend paths are relative to `workbench/control_plane/src/`. Gateway paths
are relative to `apps/services/gateway/gateway/`.

**Settings.** `?tab=settings` is in `NON_ENTITY_TABS` (`app/crm/lib/urlState.ts:82`).
The URL has no `section` parameter.
`app/crm/components/PipelineSettings.tsx:150` (measured 2026-10-13) draws
every card on one page: Setup, Access, the stage cards, Fields and Sync
health. `CrmRail.tsx:172` draws the settings row last. Saved views already
nest at depth 1 through `RailRow`.

**Stages.** No status table has a column that hides a row.
`core.assert_writable` (`routes/crm/core.py:1723`) refuses every Mirror write
to `MIRROR_SETTINGS_TABLES` (`core.py:1663`). `orderLanes`
(`app/crm/lib/board.ts:115`) sorts the open group of a Mirror board by
probability.

**Fields.** `crm_field_defs` (`244_crm_mirror_columns.sql:92`) describes custom
fields only, and only the sync writes it. `options` is a list of
`{label, value}`, and a record stores the `value`. `GET /crm/fields/{entity}`
(`routes/crm/fields.py:53`) is read only. `POST /crm/leads/{id}/convert`
(`routes/crm/pipeline.py:608`) copies the fixed columns only.

**Boards.** `app/projects/components/TaskBoard.tsx:949` and
`app/tasks/components/TaskBoard.tsx:282` draw a column with `overflow-hidden
rounded-lg`. A `h-1 w-full` stripe sits on top (`:955` and `:294`). The
rounded corner clips the stripe into a sliver at each end. That is the
owner's complaint. `app/crm/components/KanbanBoard.tsx:124` draws a third
column shape, and its card at `:257` is not `TaskCardShell`.

**Agents.** `crm-assistant` (`apps/agents/agent-crm/agents.py:1003`) has 4
read tools and 4 write tools. `search_crm` caps a page at 25 (`agents.py:417`).
The gateway allows 100 (`core.MAX_PAGE_SIZE`). No tool reads the modules, the
reports, the field labels, the pipelines, the deal contacts, the owners or a
total. `acb_skills/skill_families.py` has no `crm` family.

**Nine facts that differ from the audit notes.** The code is the fact.

1. `ZOHO_READ_SCOPES` is at `routes/crm/connection.py:143`. Its uses are at
   `:422`, `:511` and `:547`. §19.9 cites `:98-115`, `:312`, `:354` and
   `:365`, which are old.
2. **H-171 is closed.** #439 serves the product's own AI through the Router.
   So `acompletion_with_fallback` bills, and the warning in §9 is old.
3. `agent-sales-assistant` is named in 23 files outside the docs, not 3.
   It also has a row in `dynamic_agents`. CRM-C7 item 7 lists them all.
4. **A Mirror stage keeps its first order.** `_STATUS_INSERT_SQL`
   (`crm_sync/engine.py:740`) ends in `ON CONFLICT ... DO NOTHING`. A later
   Zoho reorder or probability change never reaches the mirror. Only
   `_FORECAST_SQL` (`:748`) and `_STAGE_TYPE_SQL` (`:756`) update a row
   that exists, and they write `forecast_category` and `type` only.
5. **A stage probability does not move a mirrored forecast.** A Zoho deal
   carries its own `Probability` (`mapping.py:307`). `weightedDeal`
   (`board.ts:243`) reads the deal value first. CRM-C3 item 10 keeps that
   rule.
6. **Every mirrored stage is `gray`.** The sync never writes `color`, and the
   column default is `gray`. So the type fallback never colours a Mirror lane.
7. **The sync resets field order and visibility.** `_FIELD_DEF_SQL`
   (`engine.py:1712`, measured 2026-10-13) overwrites `position` and
   `visible` on each run.
8. **A member cannot read the mode.** `GET /crm/settings`
   (`routes/crm/settings.py:277`) needs an admin.
9. **The palette exemption is written down.** `src/lib/sharedTaskUi.test.ts:471`
   names the CRM map in `board.ts:26` and asks for the exemption to go.

### 20.2 The slices

| Id | What the user gets | Gate | Size | Migration | Waits for |
|---|---|---|---|---|---|
| **CRM-C1** Settings sections | Child rows under the settings row. One section on each page | AGENT-SAFE | S | None | CRM-C3, because both edit `PipelineSettings.tsx` |
| **CRM-C2** One board | One column primitive for Projects, Tasks and the CRM. A stage colour that does not fight the corner | AGENT-SAFE | M | None | Nothing |
| **CRM-C3** Stages you can shape | Hide, order, colour and probability in both modes. A Mirror overlay that the sync never writes | AGENT-SAFE | M | 257 | CRM-C2 merged, because both edit three files |
| **CRM-C4a** Field studio, the backend | The field routes, the `custom` write path, the layout read and the reader filters (Native) | AGENT-SAFE. Flag `CRM_FIELD_STUDIO_ORGS`, shipped empty | L | 260 | Nothing |
| **CRM-C4p** Field studio, the shared client | The layout read and its hook, one `FieldInput` for each type, the empty value and the Mirror lock | AGENT-SAFE. The same flag | S | None | CRM-C4a merged |
| **CRM-C4b** Field studio, the record UI | Custom fields in the forms, the Fields tab by layout, the Columns control and the filter bar | AGENT-SAFE. The same flag | M | None | CRM-C4p merged |
| **CRM-C4c** Field studio, the studio UI | Create, rename, order, hide, sections, picklists, required and defaults in the `fields` section | AGENT-SAFE. The same flag | M | None | CRM-C1 and CRM-C4p merged |
| **CRM-C5** Field studio to Zoho | The C4 studio and the C3 stage order write to Zoho (Mirror) | AGENT-SAFE to build. 🔴 OWNER-GATE to turn on, and for the first live write | L | None | CRM-C4a and CRM-C4c, the §19.9 consent, its own spec audit |
| **CRM-C6** Field mapping | Lead conversion mapping, the CRM-Q7a Field map and lookup targets | AGENT-SAFE | M | The next free number at build. WS-58 MD-2d took 259 | CRM-C4a, CRM-Q7a merged |
| **CRM-C7** AI reach | `crm-assistant` reads what a member can read. Every agent can reach the CRM. `agent-sales-assistant` goes | AGENT-SAFE | M | 256 (254 and 255 were taken) | Nothing |

**Migration numbers (R1).** Measured again on 2026-10-13. 253 to 256 are
merged, and 256 is CRM-C7 (`256_remove_sales_assistant.sql`). 257 is
CRM-C3 (`257_crm_stage_overlay.sql`). This section reserves **260** for
CRM-C4a. A reservation is advisory. Each slice takes the next free number at
build time and checks it again at merge.

**WS-58 MD-2d took 259 (measured 2026-10-14).** It merged
`259_user_settings_my_day_prefs.sql`. So CRM-C6 has no reservation. It takes
the next free number at build.

### 20.3 Dispatch order and parallel work

1. **Wave 1, in parallel: C7, C2 and C3.**
   - C7 touches the agent, `acb_skills`, the orchestrator and new gateway
     files. It edits no file of C2 or C3.
   - C2 owns the colour half of `app/crm/lib/board.ts` and `KanbanBoard.tsx`.
     The colour half is `TONES`, `TYPE_TONES`, `TONE_COLORS` and `statusTone`.
   - C3 owns `orderLanes` and `weightedDeal` in `board.ts`, and the grids in
     `PipelineSettings.tsx`. C3 takes its colour list from `ACCENT_HUES`,
     never from `TONE_COLORS`, which C2 deletes.
   - C2 and C3 both edit `board.ts`, in hunks that do not overlap. The one
     that merges second rebases.
   - **C2 merges before C3 for `PipelineSettings.tsx`.** C2 changes only its
     colour imports and three colour lines (§20.5 item 9). C3 rebases on C2
     for that file.
2. **Wave 2: C1.** It splits `PipelineSettings.tsx`, so it starts after C3
   merges. It does not touch `KanbanBoard.tsx`, so it may run beside C2.
3. **C4 is four slices (§20.7), with this order.**
   - **C4a starts now.** It is the backend, and it may run beside C1. It
     edits no file of C1.
   - **C4p follows C4a.** It is the shared client: the layout read, its
     hook and `FieldInput`. C4b and C4c both use it.
   - **C4b and C4c follow C4p, in parallel.** C4b draws the custom fields on
     the record page and the lists. C4c fills the `fields` section that C1
     makes.
   - **The split.** C4b owns the record and list files (§20.7, C4b Files).
     C4c puts its code in a new `lib/fieldStudio.ts` and in new
     `components/FieldStudio*.tsx` files. Beyond those, C4c edits only
     `FieldsCard.tsx`. So no file is in both slices.
   - **Branching.** Cut C4p from the trunk after C4a merges. Cut C4b and C4c
     from the trunk after C4p merges. No C4 branch starts from another
     unmerged C4 branch.
4. **Wave 4: C6.** It needs the C4a columns and the merged CRM-Q7a card.
5. **Wave 5: C5.** It needs the C4c studio and the §19.9 consent.

`app/crm/page.tsx` is the hot file. C2 changes only the `KanbanBoard` props.
C3 changes only the quick create dialog (`<QuickCreateModal>`, `page.tsx:1123`)
and the move and lost dialog (`<MoveModal>`, `:1148`). C1 starts after C3 merges. So no two slices edit `page.tsx`
at the same time.

C1 may edit these hunks of `page.tsx` and no other. The line numbers come
from a measurement at `be8a5db7e`, which holds C3.

- `viewLine`, the settings text at `:600-601`.
- One new section handler beside `chooseView` (`:622`).
- The two `CrmRail` call sites: the phone drawer at `:773` and the desktop
  column at `:802`.
- The banner `onOpenSetup` at `:812`.
- The settings branch at `:925-956`.
- One new effect that sends a missing, unknown or hidden section to the
  default through `replaceView`.

### 20.4 CRM-C1: Settings sections

**Status.** 🔨 Built 2026-10-13 on branch `crm-c1`. No migration and no
flag. See "Built as" at the end of this section.

**Gate.** AGENT-SAFE. Frontend only. No migration and no flag, because the
same cards show in a new place.

**Audit (2026-10-13).** The spec auditor gave GO-NARROWED. The owner decided
each finding, and this section holds the result. The anchors below come from
a measurement at `be8a5db7e`, which holds C3.

**Scope.**

1. While `?tab=settings` is open, the rail row "CRM settings" shows child
   rows. Each child is a `RailRow` with `depth={1}`, as a saved view is.
   While a child row is open, the rail does not highlight the parent row.
2. The sections:

   | Id | Label | Shows for | Mode |
   |---|---|---|---|
   | `setup` | Setup and sync | Admin | Both |
   | `access` | Access | Admin | Both |
   | `stages` | Deal stages | Each member with CRM access | Both |
   | `lead-statuses` | Lead statuses | Each member with CRM access | Both |
   | `lost-reasons` | Lost reasons | Each member with CRM access | Both |
   | `fields` | Fields | Admin | Both |
   | `field-mapping` | Field mapping | Admin | Mirror. Native too after CRM-C6 |
   | `sync-health` | Sync health | Admin | Mirror |

   A row that the caller or the mode cannot use does not show. One list in
   the new `app/crm/lib/settingsSections.ts` holds this table. The rail and
   the page both read it.
3. **A `null` mode reads as Native.** `CrmMode` can be `null`
   (`lib/connect.ts:15`), and `useCrmMode` returns it
   (`lib/useCrmMode.ts:107`). The page treats only `"mirror"` as Mirror
   (`page.tsx:949`). So `settingsSections.ts` treats `null` as `native`.
4. **The cards of each section.**

   | Section | The cards it draws |
   |---|---|
   | `setup` | `SetupHub`, for an admin |
   | `access` | `AccessPanel`, for an admin |
   | `stages` | `PipelineSections` and the deal grid |
   | `lead-statuses` | The lead grid |
   | `lost-reasons` | The reason grid, or the reason card |
   | `fields` | `FieldsCard` |
   | `field-mapping` | `FieldMapCard`, for an admin in Mirror mode |
   | `sync-health` | `SyncHealthCard`, for an admin in Mirror mode |

   No section is empty for an admin or a member, in Mirror, Native or `null`
   mode. The page hides a section that the caller or the mode cannot use.
5. **The URL** is `?tab=settings&section=<id>`. `urlState.ts` parses
   `section` only when the tab is `settings`, as it does `module`
   (`urlState.ts:231` and `:256`). `selectTab` (`:434`) clears `section`.
   An unknown value parses as `null`.
6. **The default section** is `setup` for an admin and `stages` for a
   member. A missing, unknown or hidden section opens the default through
   `replaceView`. One new effect in `page.tsx` does this. So Back does not
   return to the bad URL.
7. **A click on a child row** calls `pushView`. No code calls `router.push`
   or `router.replace` (#914). On a phone, the click also closes the drawer,
   as `chooseView` does (`page.tsx:622`).
8. **`section` is an optional prop of `PipelineSettings`.** With a value,
   the component draws the cards of that section only. With no value, it
   draws every card, as it does today. So `crmQ9.test.ts`,
   `crmQ7a.test.ts`, `crmC3.test.ts` and `mirror.test.ts` keep working.
9. **The title.** The page draws one section, and the cards do not change.
   The section label shows in the `AppTopBar` subtitle, for example
   "Settings · Deal stages". `viewLine` (`page.tsx:600-601`) gives this text
   in place of "Setup, access, pipelines and statuses".
10. **The error boundary.** `boundaryKey` (`lib/boundary.ts:25`) adds
    `section` to the key that it returns at `:30-31`. So an error clears
    when the member opens another section.
11. **The setup link.** The mirror banner and the title-bar line open
    `?tab=settings&section=setup`. Only the hub offers "Change setup"
    (CRM-X0 item 1).
    - `SETUP_HREF` (`lib/setup.ts:18`) becomes
      `/crm?tab=settings&section=setup`.
    - `SetupLink` (`components/MirrorBanner.tsx:80`) draws a `next/link`
      `<Link>`. That is the server round trip that #914 removed. C1 makes
      its click call `pushView` with `SETUP_HREF`.
    - The banner `onOpenSetup` (`page.tsx:812`) opens the `setup` section.
      It does not call `chooseView("settings")`.
    - `crmX0.test.ts:243` looks for `chooseView("settings")` at
      `page.tsx:812`. C1 changes that line, so C1 changes the fence in the
      same slice. If the `href` of `SetupLink` goes, C1 also changes the
      check at `crmX0.test.ts:239`.
12. On a phone, the child rows show in the phone rail, as saved views do.

**Non-goals.** No change to a card. No new route. No search in settings.

**Files.** Paths are relative to `workbench/control_plane/src/`.

- `app/crm/components/CrmRail.tsx`.
- `app/crm/components/PipelineSettings.tsx`. The cards start at `:150`.
  The docstring at `:6-10` names a Connection card, and it says that
  Fields and Sync health wait. The Setup hub holds the connection, and both
  cards exist. C1 corrects the docstring.
- `app/crm/page.tsx`, in the hunks that §20.3 names and no other.
- `app/crm/lib/urlState.ts`.
- `app/crm/lib/setup.ts:18`.
- `app/crm/components/MirrorBanner.tsx:80`.
- `app/crm/lib/boundary.ts:25`.
- `app/crm/components/crmX0.test.ts:243`.
- `app/crm/lib/history.test.ts`, for the `next/link` fence.
- `app/crm/lib/settingsSections.ts` (new) and
  `app/crm/components/crmC1.test.ts` (new).

**Done when.**

1. A vitest shows the visible sections for an admin and a member, in
   Mirror, Native and `null` mode. Each visible section draws at least one
   card.
2. A vitest shows that a member in Native or `null` mode sees `stages`,
   `lead-statuses` and `lost-reasons` only. Each of the three draws its grid
   or its card.
3. A vitest shows that `section=sync-health` in Native mode resolves to the
   default through `replaceView`.
4. A vitest shows that a child-row click calls `pushView` with the section.
   On a phone, the click also closes the drawer.
5. A vitest shows that `selectTab` clears `section`, and that `section` on
   another tab parses as `null`.
6. A vitest shows that `PipelineSettings` with no `section` draws every card
   of today.
7. A vitest shows that `boundaryKey` changes when only the section changes.
8. A vitest renders `CrmRail` with the settings tab open. It finds the
   depth-1 child rows, and each row is a `RailRow`.
9. A fence refuses a `next/link` `<Link>` under `src/app/crm`. It lives in
   `history.test.ts` or in a new test. `SetupLink` calls `pushView`.
10. `railRows.test.ts` passes.
11. The `visual-review` skill shows the rail and one section. Check light
    mode, dark mode, compact density, a changed accent and phone width.

**Fences.** `app/crm/components/crmC1.test.ts`,
`app/crm/components/crmX0.test.ts`, `app/crm/lib/history.test.ts` and
`src/lib/railRows.test.ts`.

**Verification.**

```bash
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm src/lib/railRows.test.ts
```

**Built as (2026-10-13, branch `crm-c1`).**

- `app/crm/lib/settingsSections.ts` holds the table of item 2. It also
  holds `visibleSections`, `defaultSection`, `shownSection` and
  `sectionRedirect`. It imports only a type from `connect.ts`, because
  `urlState.ts` imports it to parse `?section=`.
- `urlState.ts` adds `section` to `CrmView` as an optional field, and the
  new `selectSection(view, id)`. That function opens the settings tab and
  keeps an open record.
- `CrmRail.tsx` exports `SettingsSectionRows`. It has no hook, so the test
  reads its element tree. The page passes `settings={railSettings}` at both
  rail call sites.
- **The redirect changed in review, and this changes item 6 and done-when 3.**
  The effect rewrites only a missing or unknown section. A known section
  that the caller cannot open draws the default, and its URL stays. So
  `section=sync-health` in Native mode shows Setup and sync and keeps its
  URL. No rewrite runs while the access read loads or is stale, or while the
  mode read failed (`readFailed` from `useCrmMode`). In those states the
  caller is a guess, and a rewrite would lose an admin's link.
- `boundaryKey` reads the section on screen (`withShownSection`). So a
  settings URL with no section mounts its subtree once.
- The unsaved edits of the settings rows live in the CRM store
  (`settingsDrafts`, `draftOf`). A section change keeps them. A re-read of a
  row drops its draft, as the local state did before.
- `SetupLink` is an `<a>` with `href={SETUP_HREF}`. Its click calls
  `pushOnPlainClick` in `lib/history.ts`. A plain left click calls
  `pushView`. A middle click or a click with a modifier key stays the
  browser's. The `href` check at `crmX0.test.ts:239` did not change.
- `history.test.ts` refuses a `next/link` import under `src/app/crm`, and it
  skips its own file, because its fixtures name `next/link`. It also refuses
  an in-app `<a href>` whose click does not call `pushView`, `replaceView`
  or `pushOnPlainClick`. A link may pass for three other reasons:
  - It opens a new tab.
  - Its href starts with `#`, `mailto:`, `tel:` or `http`.
  - A `crm-link-external:` comment with a reason stands just before it.
- A click on the section or the view on screen adds no history entry.
- Each card heading is the label of its rail row. "Pipelines and stages"
  is now "Deal stages", "Lead Status" is "Lead statuses", the hub heading
  is "Setup and sync", and `FIELD_MAP_TITLE` is "Field mapping". In Mirror
  mode an admin's pipelines list reads "Pipelines", because the editor
  below it is "Deal stages".
- page.tsx also changes its import lines, `MirrorContext` and the
  `CrmGate` call. §20.3 does not name them, and the review fixes need them.
- Fences: `components/crmC1.test.ts` (31 tests) and `lib/history.test.ts`
  (14 tests). The first build proved 11 mutations, and the review fixes
  proved 14 more. Each turned a fence red.
- The verifier checked the rail and one section in a browser.

### 20.5 CRM-C2: One board

**Gate.** AGENT-SAFE. Frontend only. No migration and no flag. The change is
the look of three boards, and the `visual-review` skill is its gate.

**The decision: an inset stage chip, and no stripe.** The column header holds
one chip inside the column's own padding. The chip holds a dot, the stage
name and the count. The column frame stays neutral.

**Why this design.**

- **A top stripe** is the defect. A bar under `overflow-hidden rounded-lg`
  meets the curve of the corner, and the clip leaves a sliver at each end.
  No radius fixes it, because a cap must touch the edge.
- **A coloured left edge on the column** collides with CRM-X3. A red left
  edge already marks an overdue card.
- **A tinted block across the top of the column** fixes the clip. But twelve
  lanes then read as twelve colour blocks, and the cards lose the eye.
- **The inset chip** never touches the column edge, so no corner clips it.
  Its radius is `rounded-md`, one step under the column's `rounded-lg`, so
  the two curves nest. Colour stays in one small area of each lane.

**The chip tones.** A coloured hue uses `soft` for the fill and `text` for
the name. The gray hue uses its `chip` tone (`statusAccent.ts:93`). That
tone is `bg-secondary text-muted-foreground`. The gray `soft` is
`bg-muted/40` (`:90`), and that fill is too faint to read as a chip. The dot
uses `dot` in every hue.

**How it meets `DESIGN_SYSTEM.md`.**

- Rule 4 of `AGENTS.md`: the hue comes from `statusAccent()` only.
- §4: every radius is a named utility, never `rounded-[..]`.
- §7: colour is never alone. The name is always text. A won, a lost and an
  on-hold lane also show an icon that `Icon` already serves.
- Light and dark mode: `soft` is a 10 % tint of a status token.
  `src/lib/theme/contrast.test.ts` measures `text` on that tint in both
  modes.
- Compact density: the chip uses `px-2 py-1` and the root font size, and no
  fixed height. So it scales with the density.
- A changed accent: a lane hue never follows the member accent, because
  `blue` maps to `info`. The drop-target ring and the focus ring use
  `primary`, so they do follow the accent.

**Three colours change on the CRM board.** These are the visible results of
the move from `TONES` to `statusAccent`. They are intended.

| Stored colour | Before (`TONES`) | After (`statusAccent`) | What a member sees |
|---|---|---|---|
| `blue`, `sky`, `cyan` | `bg-primary` | `info` | A blue lane stops following the member accent |
| `violet`, `purple`, `pink` | `bg-accent`, which is orange | `violet` | The seeded "Proposal" lane changes from orange to violet |
| `orange` | `bg-accent` | `amber`, the `warning` token | An orange lane reads as amber |

**Scope.**

1. **The primitive.** New `src/components/board/Board.tsx`, the horizontal
   scroller, and `src/components/board/BoardColumn.tsx`, one lane. It is a
   shared component, not a headless primitive. So it lives beside
   `TaskCardShell`, not in `src/components/ui/`.
2. **The props of `BoardColumn`.**
   - `header`: an object with `accent` (a `StatusAccent`), `title`, `count`
     and an optional `icon`. `header={null}` draws a column with no header.
   - `totals`, an optional slot under the chip, for the CRM money line.
   - `empty`, the text of an empty column.
   - `dropTarget`, a boolean.
   - `onAdd`, which draws "+ Add" at the foot when it is set.
   - `headerActions` and `children`.
3. **The frame.** `w-72` in all three apps, `rounded-lg border border-border
   bg-muted/30` and `p-2`. The body scrolls down, and the board scrolls
   across.
4. **The states.** Empty shows a dashed `rounded-md` box with the `empty`
   text. A drop target adds `ring-2 ring-primary/40`. The frame keeps its
   size during a drag.
5. **Projects swimlanes.** A swimlane cell (`projects/.../TaskBoard.tsx:1052`)
   is a column with no header. It renders `BoardColumn` with `header={null}`.
   The swimlane header row (`:1009`) draws the column headers once, above
   all lanes. It stays a row of its own. It drops its `border-l-2` bar, and
   each header uses the same chip as `BoardColumn`. New
   `src/components/board/StageChip.tsx` holds the chip, and both read it.
6. **The cards.** Every card renders through `TaskCardShell`. The CRM keeps
   its card content. If the shell lacks a prop that a CRM card needs,
   extend the shell. The overdue edge of CRM-X3 is one such prop. The CRM
   card passes these two props, which `sharedTaskUi.test.ts:574` requires:
   - `completed={false}`, as a literal with a comment. A won or a lost deal
     is closed, not done. The lane chip says so, and the card is not struck
     through.
   - `atCursor`, true for the card whose record the sheet shows. CRM-X4
     `j` and `k` move it. Else false.
7. **The CRM colours.** Delete `TONES`, `TYPE_TONES`, `TONE_COLORS` and
   `statusTone` from `app/crm/lib/board.ts`. A new `stageAccent(status,
   mode)` in `board.ts` calls `statusAccent()` and holds no class string.
   Extend `statusAccent.ts`:
   - Add the aliases that `TONES` offered: `slate` to gray, `sky` and
     `cyan` to blue, `emerald` and `teal` to green, `rose` to red, `pink`
     to violet.
   - Add an input for the CRM stage type: `won` green, `lost` red,
     `on_hold` amber, `ongoing` blue. It comes after the stored colour and
     before the name. An `open` stage falls through to the name and the
     position.
   - In Mirror mode, `stageAccent` passes no stored colour, because every
     mirrored row is `gray` (§20.1 fact 6). CRM-C3 owns the Metorite colour
     of a Mirror stage. C2 adds no column.
8. **Every caller of the deleted names.** `npx tsc --noEmit` fails until
   each one changes. Each caller moves to `stageAccent(...).dot`:
   - `app/crm/components/PipelineSettings.tsx:40-41`, `:65` and `:407`. The
     colour list at `:65` reads `ACCENT_HUES`.
   - `app/crm/components/RecordList.tsx:36` and `:77`.
   - `app/crm/components/Reports.tsx:28`, `:146` and `:203`.
   - `app/crm/components/StatusPill.tsx:24`, `:120` and `:173`.
   - `app/crm/components/mirror.test.ts:195`, and the `statusTone` tests
     at `app/crm/lib/board.test.ts:15` and `:136-148`.
9. **`PipelineSettings.tsx` has two owners.** C2 owns its colour imports
   and the three colour lines of item 8 only. C3 owns the grids. **C2
   merges first.** C3 rebases on C2 for that file. There is no re-export of
   `statusTone`, because a kept alias is the second palette that rule 4
   forbids.
10. **The palette fence.** In `sharedTaskUi.test.ts`, widen `SCOPE` to
    `app/(projects|tasks|crm)/` and delete the exemption at `:471-477`.
11. **The registry fence.** New `src/lib/boards.test.ts`, in the shape of
    `railRows.test.ts`. `BOARDS` lists the three board files:
    `app/projects/components/TaskBoard.tsx`,
    `app/tasks/components/TaskBoard.tsx` and
    `app/crm/components/KanbanBoard.tsx`. The test reads each class list as
    a set of tokens, so the order of the classes does not matter.
    - Each board file imports `BoardColumn` from
      `@/components/board/BoardColumn`.
    - No class list in a board file holds `shrink-0`, `flex-col` and a
      width token together. A width token is `w-<n>` or `w-[...]`.
    - Each board file renders `<TaskCardShell`, or imports one component
      file that renders it. One level of indirection is allowed, because
      Tasks reaches the shell through `TaskCard.tsx:364`.
    - **The stripe.** No class list in a board file, or in
      `src/components/board/`, holds `w-full` together with `h-0.5`, `h-1`
      or `h-1.5`. The scope is these files only. So the progress bars at
      `email/components/automation/AISettingsView.tsx:151` and
      `projects/components/RelationsBlock.tsx:212` stay legal.
    - The radius test at `sharedTaskUi.test.ts:633` moves here, over the
      three boards.

**Non-goals.** No change to the drag logic, `DropGap` or `lib/boardDrop.ts`.
No CRM-X8 feature, such as card fields or a folded lane. The CRM keeps
native HTML5 drag.

**Files.**

- New: `src/components/board/Board.tsx`, `BoardColumn.tsx` and
  `StageChip.tsx`, and `src/lib/boards.test.ts`.
- Shared: `src/components/TaskCardShell.tsx`, `src/lib/statusAccent.ts`,
  `src/lib/statusAccent.test.ts` and `src/lib/sharedTaskUi.test.ts`.
- Boards: the two `TaskBoard.tsx` files and
  `app/crm/components/KanbanBoard.tsx`.
- CRM colour callers: `app/crm/lib/board.ts`, `board.test.ts`,
  `PipelineSettings.tsx` (item 9), `RecordList.tsx`, `Reports.tsx`,
  `StatusPill.tsx` and `mirror.test.ts`.

**Done when.**

1. `boards.test.ts` passes. It fails when a board draws its own column, in
   any class order. The PR shows it red first.
2. `sharedTaskUi.test.ts` passes with `app/crm` in `SCOPE`, and it fails
   while `TONES` exists.
3. `statusAccent.test.ts` shows each new alias and each stage type. The
   test "category %s and the name %j resolve to the same hue"
   (`statusAccent.test.ts:117-124`) still passes.
4. A Mirror board with every stage `gray` shows won green, lost red and
   on-hold amber.
5. `npx tsc --noEmit` passes, and no file names `statusTone` from
   `app/crm/lib/board`.
6. The `visual-review` skill shows the three boards side by side, and the
   Projects swimlanes. Check light mode, dark mode, compact density, a
   changed accent and phone width. No chip has a clipped corner. The
   "Proposal" lane is violet.

**Fences.** `src/lib/boards.test.ts`, `src/lib/sharedTaskUi.test.ts`,
`src/lib/statusAccent.test.ts`, `src/lib/theme/contrast.test.ts` and
`app/crm/lib/board.test.ts`.

**Verification.**

```bash
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib src/app/crm src/app/projects src/app/tasks
```

**Built as (2026-10-13, branch `crm-c2`).**

- `src/components/board/` holds `Board.tsx`, `BoardColumn.tsx` and
  `StageChip.tsx`. `Board` takes `scroll="own"` (My Tasks, the CRM) or
  `scroll="parent"` (Projects, where the canvas scrolls).
- `BoardColumn` has the props of item 2. It also has five more:
  `addLabel`, `overlay` (the refused-drop layer), `as` (`ul` for Projects),
  the drag handlers, and `hidden`. CRM-C3 wires `hidden`, which draws a
  muted "Hidden" word beside the chip.
- `BoardHeaderCell` in `BoardColumn.tsx` draws the Projects swimlane head
  row. Each head has the lane width and padding, so its chip stands over
  the chip of a lane.
- The chip uses the `chip` slot of the hue. For a coloured hue that slot is
  `soft` plus `text`. For gray it is `bg-secondary text-secondary-foreground`.
  The review changed the gray ink, because `text-muted-foreground` on
  `bg-secondary` measured 4.33 : 1 in light mode. `contrast.test.ts` now
  fails a chip that draws a pair it does not measure at AA.
- A lane is `role="group"` with the lane name. It is not a `<section>`
  landmark.
- The CRM card is a `role="button"`, so `cardLabel` (`lib/cardLabel.ts`)
  gives it a full name. That name holds the money or the company, the next
  step, "Overdue" and the lost-reason warning.
- The settings colour picker shows a stored name that it does not offer
  (`orange`, `teal`, `sky`) first, marked "custom", with the hue it draws
  (`lib/colorOptions.ts`).
- The radius check in `boards.test.ts` is advisory. `--radius-lg` and
  `--radius-xl` are one value, so it cannot catch a change that shows.
- A lane with an icon (won, lost, on hold) shows the icon in the place of
  the dot. `stageIcon` in `board.ts` holds the three names.
- `stageAccent` passes no index. So an open stage with no keyword in its
  name is gray on every surface. A lane that the board hides changes the
  colour of no other lane.
- `RecordList`, `Reports`, `StatusPill` and the settings dot read the mode
  from `CrmModeContext` (`lib/modeContext.ts`). `page.tsx` provides it from
  `ctx.mode`. So a mirrored won stage is green on each of them and on the
  board. Fence: `components/crmC2.test.ts`.
- `TaskCardShell` has a new `overdue` prop, for the red edge of CRM-X3.

### 20.6 CRM-C3: Stages and statuses you can shape, in both modes

**Status.** 🔨 Built 2026-10-13 on branch `crm-c3`, migration 257. The two
items that waited for CRM-C2 are built after its merge. The label fix of
items 7 and 8 (task #1096) merged 2026-10-30 in PR #1533, with review rounds
1 and 2. The saved restart of a stopped read (task #1117) is built
2026-10-31 on `crm-label-restart-mt-4062833c`, not merged. See "Built as" at
the end of this section, and "Fixed 2026-10-30".

**Gate.** AGENT-SAFE. No flag. With no overlay value set, each board, list
and report shows what it shows today. Item 7 is a fix of the sync.

**Waits for.** CRM-C2 merged. C2 and C3 share `PipelineSettings.tsx`,
`StatusPill.tsx` and `app/crm/lib/board.ts`. C2 merges first, and C3
rebases on it.

**The model.** Each stage, status and lost reason has two sets of values.
The **source values** come from Zoho in Mirror mode, and from the admin in
Native mode. The **overlay values** are Metorite-only. The sync never writes
them, and no Zoho write reads them. The **effective value** is the overlay
value when it is set, else the source value.

One exception: the merge door of item 8 writes the overlay of the row that
it keeps (task #1096).

**Migration 257 (expand only, R6).** Each new column is nullable or has a
default. The three tables already have the tenant key and FORCE RLS (241).

| Table | New columns |
|---|---|
| `crm_deal_statuses` | `hidden BOOLEAN NOT NULL DEFAULT false`, `ui_position INT NULL`, `ui_probability SMALLINT NULL` (0 to 100), `ui_color TEXT NULL`, `ext_id TEXT NULL`, `source_gone_at TIMESTAMPTZ NULL` |
| `crm_lead_statuses` | `hidden`, `ui_position`, `ui_color`, `ext_id`, `source_gone_at` |
| `crm_lost_reasons` | `hidden` |

The migration also adds one partial unique index on each status table:
`(organization_id, ext_id) WHERE ext_id IS NOT NULL`. `ext_id` holds the id
of the Zoho picklist value. `ui_color` is the Metorite colour of a Mirror
stage, which CRM-C2 leaves to this slice.

**Scope.**

1. **The overlay door.** New `core.MIRROR_OVERLAY_COLUMNS` maps each of the
   three tables to its overlay columns. The deal set is `hidden`,
   `ui_position`, `ui_probability`, `ui_color` and `max_dwell_days`.
   `max_dwell_days` is in it because UX-Q5 allows it (§19.4). The lead set
   is `hidden`, `ui_position` and `ui_color`. The lost reason set is
   `hidden`.
2. **The guard.** In Mirror mode, `assert_writable` lets a settings write
   pass only when each written column is in `MIRROR_OVERLAY_COLUMNS`. Any
   other column still gives 409 `mirror_mode_settings`.
3. **The edit routes.** `StatusIn` (`routes/crm/admin.py:63`) and
   `LostReasonIn` take the new fields.
   - Mirror mode accepts the overlay fields only.
   - Native mode accepts `hidden` and every source field. It refuses a
     `ui_*` field with 422, because a Native admin edits the source columns
     directly.
4. **The order route.** New `PUT /crm/statuses/{kind}/order`. Only an admin
   calls it.
   - The body is `{"ids": [uuid, ...]}`, the full ordered list of that
     kind.
   - It writes `position` in Native mode. In Mirror mode it writes
     `ui_position` on every row of the kind. All in one transaction.
   - It gives 422 when the list is not exactly the org's ids of that kind.
   - CRM-C5 (§20.8 item 2) sends this route to Zoho when its flag is on.
5. **The wire contract.** `StatusModel` keeps its fields `position`,
   `probability` and `color`. They now carry the **effective** value. So
   each reader of today gets the effective value with no change. New
   fields serve the settings UI: `source_position`, `source_probability`,
   `source_color`, `hidden`, `source_gone_at`, `ext_id` and `admin_order`.
   `admin_order` is true when a row of that kind has `ui_position`.
6. **One SQL helper.** New `core.EFFECTIVE_STATUS_COLUMNS` is the one SELECT
   list of the effective and the source columns. No route computes an
   effective value on its own. These reads use it:
   - the lanes of `GET /crm/pipeline` (`routes/crm/pipeline.py:417`, `:422`
     and `:432`).
   - the stage list of the reports (`routes/crm/reports.py:230`).
   - `GET /crm/pipelines` (`routes/crm/pipelines.py:108`), which reads raw
     `s.probability` today. CRM-C7 reads this route.
   - `GET /crm/statuses/{kind}` (`admin.py:289`).
   The probability binds at `pipeline.py:530` and `reports.py:263` then
   carry the effective value with no change.
7. **The sync keeps the source values current.** `_ensure_status`
   (`crm_sync/engine.py:790`) has three callers. Only the picklist call
   (`:859`) updates a row that exists.
   - The picklist call writes `position` each time. It writes `probability`
     only when Zoho names one.
   - The pipeline stages call (`:1871`) and the record call through
     `_status_id` (`:825`) keep `DO NOTHING`. So a record pull never
     changes the order or the probability.
   - The picklist call matches a row by `ext_id` first, then by name. A
     Zoho rename then changes `name` in place. The row keeps its overlay
     and its deals.
   - **The name is the Zoho label** (task #1096). The sync names each Stage
     and Lead_Status value by `display_value`, and `actual_value` is the
     fallback. A pipeline stage takes the same rule. A Zoho rename changes
     `display_value` only, and a record carries the label.
   - A pipeline stage finds its row by the Zoho id of its map entry first,
     then by the label. The pipeline step adds a row and a membership only.
     The stage type pass (`_STAGE_TYPE_SQL`) takes the same order. A
     profile from before task #1096 has no Zoho id, so its stages go by
     name.
   - No SQL of the sync names an overlay column or `color`. The one
     exception is the merge door of item 8. `_STAGE_TYPE_SQL` (`:756`) and
     `_FORECAST_SQL` (`:748`) keep their work.
8. **A rename that collides.** A record pull can run before the picklist
   read. It then inserts a row under the new name with a NULL `ext_id`.
   The picklist call finds the `ext_id` row with the old name, and a rename
   would break `uq_crm_deal_statuses_org_name`. The rule:
   - The `ext_id` row survives, because it holds the overlay.
   - A new fenced door, `core.merge_status_from_source`, does the merge in
     one transaction. Only `gateway/crm_sync/` may call it.
   - It repoints each reference from the name row to the `ext_id` row:
     `crm_deals.status_id` or `crm_leads.status_id`, and
     `crm_pipeline_stages.status_id`. A pipeline that holds both rows keeps
     one membership, at the place of the `ext_id` row.
   - `crm_status_changes` holds names as text and has no foreign key. The
     merge needs no repoint there, because the new name stays the name.
   - A saved view (`crm_views`) whose `status` filter holds the id of the
     name row gets the id of the `ext_id` row.
   - **The overlay rule** (task #1096). The overlay of the `ext_id` row
     wins. A NULL overlay column of the `ext_id` row takes the value of the
     name row. An empty `required_fields` of the `ext_id` row takes the
     list of the name row.
   - **The hidden rule** (task #1096, review round 1). `hidden` is NOT
     NULL, so the merge cannot tell "never set" from "shown on purpose".
     The merged row shows when either row showed (`k.hidden AND d.hidden`).
     An admin can hide the empty `ext_id` lane while the name row holds the
     deals. A lane that shows in error costs less than a hidden lane that
     holds deals. A hidden lane moves to the end and leaves the stage
     pickers.
   - It then deletes the name row and renames the `ext_id` row.
   - The savepoint never swallows a failed merge. A failure fails the
     picklist step, and the sync logs it.
9. **A stage that leaves Zoho.** The gone rule runs only in a run that read
   the Stage or Lead_Status picklist definition (`engine.py:1566-1575`). A
   run that could not read it marks nothing.
   - It applies only to a row with a non-null `ext_id`. A stage that only a
     pipeline lists (`engine.py:1854`) and `UNKNOWN_STATUS` never get
     `source_gone_at`.
   - A row with an `ext_id` that the picklist no longer lists gets
     `source_gone_at = now()`. The sync never deletes it.
   - A value that comes back clears `source_gone_at`.
10. **Weighted totals.** `WEIGHTED_SQL` (`core.py:130`) keeps its text. Its
    `:stage_probability` now binds the effective stage probability. A deal
    with its own probability keeps it. The stage value applies only to a
    deal with none, which is the rule of today.
    - In Mirror mode most deals carry a Zoho `Probability` (§20.1 fact 5).
      So a `ui_probability` moves the forecast of the deals with no value
      only. The settings row says so.
    - A `ui_probability` on a won or a lost stage moves no forecast,
      because `WEIGHTED_TYPES` leaves those stages out.
    - `weightedDeal` in `board.ts` reads the effective value from the wire,
      with no code change.
11. **The parity fixture.** `tests/fixtures/crm_weighted_parity.json` gets a
    `ui_probability` column. Two new kinds of case hold:
    - A deal with no probability of its own, in a stage with
      `ui_probability`. The result follows `ui_probability`.
    - A deal with its own probability, in the same stage. The result does
      not change.
12. **The lane order.** `orderLanes` keeps its four groups: open, on hold,
    won and lost.
    - In Mirror mode with `admin_order`, each group sorts by the key
      `(ui_position IS NULL, ui_position, source position)`. A row with no
      `ui_position` sorts after each ordered row, in Zoho order.
    - The order route writes `ui_position` on every row of the kind. So
      after an admin order, only a new Zoho stage has none, and it goes to
      the end of its group.
    - In Mirror mode without `admin_order`, open stages sort by the
      effective probability, as today. Native mode sorts by `position`.
    - The Leads board takes the same key.
13. **Hidden.** These rules hold for a row with `hidden = true`, and for a
    row with `source_gone_at` set.
    - No picker offers it, except as the current value of a record. The
      pickers are the move dialog (`MoveModal.tsx`), quick create
      (`QuickCreateModal.tsx`), the filter bar (`FilterBar.tsx`), the lost
      dialog and `StatusPill.tsx`.
    - A board shows its lane only when the lane holds records in the
      current view. The lane sits at the end of its group
      (`lib/emptyStages.ts`, `visibleLanes`). `KanbanBoard.tsx` passes a
      `hidden` prop, and `BoardColumn.tsx` (CRM-C2) draws the "Hidden" mark.
    - Reports count the deals in it, because data stays data.
    - The server does not refuse a move into it, because Zoho can move a
      deal there.
    - Settings shows a row with `source_gone_at` as "Removed in Zoho".
14. **Mirror mode gets an editor.** For an admin, the Deal stages, Lead
    statuses and Lost reasons sections become editable in Mirror mode. Each
    row shows the Zoho value beside the Metorite value. A drag calls the
    order route.
    - "Reset to Zoho" on a row sets `ui_probability` and `ui_color` to
      NULL. It does not change `hidden` or `max_dwell_days`.
    - "Reset order to Zoho" on a section sets `ui_position` to NULL on every
      row of that kind.
15. **Native mode adds hide.** A hide of the default stage, or of the only
    `won` or `lost` stage, gives 422. The same holds for the default lead
    status.
16. **Colour.** The picker offers `ACCENT_HUES`. Mirror writes `ui_color`.
    Native writes `color`. C3 changes `stageAccent` in `board.ts`: in Mirror
    mode a set `ui_color` wins, else the C2 type rule applies.

**Non-goals.** No write to Zoho (CRM-C5). No order for each pipeline: a
pipeline is an ordered subset of the one stage list (§18.1). No overlay of
the stage type or the name.

**Files.**

- New: `infra/postgres/257_crm_stage_overlay.sql`, and the new tests below.
- Gateway: `routes/crm/core.py` (`MIRROR_OVERLAY_COLUMNS`,
  `EFFECTIVE_STATUS_COLUMNS`, `merge_status_from_source`), `admin.py`,
  `pipeline.py`, `pipelines.py`, `reports.py` and `crm_sync/engine.py`.
- Frontend, after C2: `app/crm/components/PipelineSettings.tsx` (the grids),
  `StatusPill.tsx`, `app/crm/lib/board.ts` (`orderLanes` and
  `stageAccent`), and `src/components/board/BoardColumn.tsx` (the `hidden`
  prop and its mark).
- Frontend: `MoveModal.tsx`, `QuickCreateModal.tsx`, `FilterBar.tsx`,
  `KanbanBoard.tsx`, `app/crm/lib/emptyStages.ts`, `types.ts`, `api.ts`, and
  `app/crm/page.tsx` at `:1025` and `:1054` only.
- Fixture: `tests/fixtures/crm_weighted_parity.json`.
- Fence: `tests/unit/test_crm_upsert_from_source_fence.py`.

**Done when.**

1. An R8 test starts a Mirror org. An admin sets each overlay column, and
   each call gives 200. A PATCH of `name` or `probability` still gives 409.
   In Native mode a PATCH of a `ui_*` field gives 422.
2. The same test runs a full sync. The overlay columns keep their values.
   `position` and `probability` follow the Zoho picklist fixture. A second
   org does not change.
3. **Record pulls do not reorder.** A sync run that pulls records after the
   picklist leaves each stage's `position` and `probability` as the
   picklist gave them.
4. **Rename.** A Zoho fixture renames a stage and keeps its id. After the
   sync, the row has the new name, the same `id`, its overlay, and its
   deals.
5. **A rename that collides.** A record pull first inserts a row under the
   new name, and a deal points to it. The next picklist read merges it. One
   row remains, with the `ext_id`, the overlay and the new name. Each deal
   and pipeline membership of the name row now points to it. No error is
   swallowed.
6. **Removal.** A Zoho fixture drops a stage. After the sync, the row
   exists with `source_gone_at` set, and its deals keep it. Settings shows
   "Removed in Zoho". A fixture that brings it back clears `source_gone_at`.
7. **No picklist read.** A run whose picklist read fails marks no row. A
   pipeline-only stage and `UNKNOWN_STATUS` never get `source_gone_at`.
8. The order route writes `ui_position` on every row in Mirror mode, and
   `position` in Native mode. A list with a missing, extra or foreign id
   gives 422.
9. **The order key.** After an admin order, a new Zoho stage arrives. It
   sorts at the end of its group, and the other rows keep the admin order.
   `board.test.ts` shows the key in both modes.
10. **Reset.** "Reset to Zoho" on a row clears `ui_probability` and
    `ui_color`, and keeps `hidden` and `max_dwell_days`. "Reset order to
    Zoho" clears `ui_position` on every row of the kind.
11. `GET /crm/pipelines`, the lanes and the reports return the effective
    probability. The parity fixture passes on both sides, with the new
    cases of item 11.
12. A Native org hides a stage. A hide of the default stage gives 422.
13. **Hidden.** A vitest shows each picker without a hidden stage, and with
    it when it is the current value. A vitest shows a hidden lane with
    records at the end of its group with the "Hidden" mark. An R8 test
    counts a deal in a hidden stage in the pipeline report. An R8 test
    moves a deal into a hidden stage with 200.
14. **Colour.** A vitest shows a Mirror lane with `ui_color` set in that
    colour, and a Mirror won lane with no `ui_color` in green.
15. **The SQL scan.** `test_crm_mirror_readonly.py` names
    `MIRROR_OVERLAY_COLUMNS` exactly. An AST scan of `routes/crm/` and
    `crm_sync/` reads each module-level `str` constant and each literal
    argument of `text()`. In `crm_sync/` and `crm_sources/`, no such string
    names an overlay column. Python names are out of scope, because
    `engine.py:1192-1289` uses `hidden` as a local name.
16. **The scan proves itself.** A self-test plants a literal that names
    `ui_position` in a temporary module, and the scan finds it.
17. `test_crm_upsert_from_source_fence.py` puts `merge_status_from_source`
    in `NAMES`. Its allowlist names `gateway/crm_sync/` only, and a planted
    call from a route fails.
18. `crmC3.test.ts` shows the Mirror editor and both reset actions.

**Fences.** `tests/unit/test_crm_stage_overlay_r8.py` (new, R8, `_DB_GATE`),
`tests/unit/test_crm_mirror_readonly.py`,
`tests/unit/test_crm_upsert_from_source_fence.py`,
`tests/fixtures/crm_weighted_parity.json`, `app/crm/lib/board.test.ts` and
`app/crm/components/crmC3.test.ts` (new).

**Built as (2026-10-13).** Migration 257 holds the columns and the two
partial unique indexes of the table above.

- **The wire.** `StatusModel` also carries `ui_position`, `ui_probability`
  and `ui_color`, so the lane order and the colour rule read the overlay as
  stored. The effective `position` folds the admin order key into one
  number. An ordered row gives its `ui_position`. Once a kind has an admin
  order, a row with none gives `1000000 + position`.
  `core.ADMIN_ORDER_TAIL` holds that number.
- **The reads.** `core.read_statuses` and `core.read_status` run the one
  SELECT list. `LostReasonModel` carries `hidden`.
- **The reset of the order.** "Reset order to Zoho" is `POST
  /crm/statuses/{kind}/order/reset`. Mirror mode only, and Native mode gets
  422. A `DELETE` on `/order` would meet `DELETE /statuses/{kind}/{status_id}`.
- **The colour.** `ui_color` must be a short colour name, else 422. The
  Native `color` keeps its rules.
- **Native hide.** The rule of item 15 binds in Native mode only. It judges
  the state after the write, on a create and on a PATCH: the payload over the
  stored row. A hidden row cannot be the default, for a stage or a lead
  status. A write that hides or retypes the only visible `won` or `lost`
  stage gets 422.
- **Two values that trade names.** The spec names the merge for a name row
  with no `ext_id`. When the name row holds the `ext_id` of another value,
  the sync renames it to `<name> [<ext_id>]`. Its own value names it again
  in the same run. A value that Zoho no longer lists keeps that name, and
  the gone rule marks it.
- **A picklist with no Zoho id.** The gone rule marks nothing when no value
  of the read has an id.
- **The pickers.** `lib/emptyStages.ts` holds `pickable` and `isRetired`.
  The filter chips are `chipsFor` in `lib/filters.ts`, because `FilterBar.tsx`
  draws chips that it does not build. `QuickCreateModal.tsx` has no status
  picker, so it needs no change, and `page.tsx` is not changed.
- **The order of a hidden lane.** `orderLanes` puts it last in its group.
  `visibleLanes` shows it only with records.
- **The Leads board has no groups by type.** It sorts by the effective
  `position`, with a hidden or a gone status last. So a lost lead status
  stays where Zoho puts it.
- **The Mirror editor.** `PipelineSettings.tsx` reads `orderStatuses` and
  `resetStatusOrder` from the store, because the page wiring is CRM-C1's.
  The Native drag keeps its PATCH of each moved row.
- **After CRM-C2 merged.** `KanbanBoard.tsx` passes `hidden` to
  `BoardColumn`, which draws the "Hidden" mark. In Mirror mode a set
  `ui_color` wins in `stageAccent`, else the C2 type rule applies (item 16).
  The Mirror colour picker takes `lib/colorOptions.ts`, with "by type" first.
- **When the sync reads the picklists.** An import and a reconcile read them
  with the field definitions. Every other run reads the Stage and Lead_Status
  picklists when discovery is due (`_discovery_due`, once in 24 hours). So a
  Zoho reorder, a Zoho probability and the Zoho id of each value reach the
  mirror within a day, with no wait for a reconcile.

**Fixed 2026-10-30 (task #1096).** The Fracktal board showed six Zoho stages
under the wrong name, and their deals sat in extra lanes at the end.

- **The cause.** The sync named each picklist value and each pipeline stage
  by `actual_value`. A Zoho rename keeps `actual_value` and changes
  `display_value`, the label. A deal carries the label in `Stage`. So the row
  with the Zoho id kept the old name. Each record pull added a row under the
  label, with no Zoho id and no pipeline place.
- **The rule.** `engine._picklist_values` and `mapping.pipeline_stages` take
  `display_value` first and `actual_value` as the fallback. The order stays
  `sequence_number`. Each pipeline stage carries the `id` of its map entry.
- **The heal.** The next picklist read of a split org names the value by
  its label. That name finds the label row, and item 8 folds it into the
  `ext_id` row. The merge moves the deals or leads, the pipeline places and
  the saved views. The overlay follows the rule of item 8.
- **The chain** (review round 1). The label of one value can be the
  `actual_value` of another. Example: S1 has `actual_value` "Alpha" and the
  label "Beta". S2 has `actual_value` "Beta" and the label "Gamma". The old
  rule named the S2 row "Beta", so each deal of S1 went onto the S2 row.
  The heal renames the rows, but a rename moves no deal. An incremental
  read lists a deal only after it changes in Zoho. So the deals of S1 stay
  under "Gamma".
- **The check of a chain.** Before it writes, `_mirror_statuses` checks
  for a row of a listed value that holds the label of another listed value.
  A row that holds its own label does not count, also when a second value
  shares that label. The check does not depend on the Zoho order. A check
  on the park of `_source_status` alone misses the chain when S2 comes
  first. The same check covers two values that trade labels. It runs inside
  `ctx.page`, so a Native org never reaches it.
- **A label that a retired value held** (review round 2). Example: Zoho
  retires S2 ("Beta"), and an admin then renames S1 to "Beta". A changed
  deal of S1 carries "Beta" and lands on the retired row. The picklist read
  parks that row as "Beta [S2]", and the deal stays in the parked lane. So
  the check also counts a retired row when a holder of the label has its
  own row. The park renames the row, so the next check finds nothing. With
  no such row, the new value adopts the retired row, and no read is due.
- **The full read of a chain.** When the check finds a row, the step queues
  ONE full read of the entity (Deals for Stage, Leads for Lead_Status). That
  read maps each record by its label again. A healed org has no such row,
  so the next picklist read queues nothing. A plain rename queues no full
  read, because the fold of item 8 moves the deals.
- **The mark of the label read** (review round 2). The queue is its own
  list, `label_reread`, in the state of the `zoho:field_rules` cursor, in
  the same transaction. The read carries the mark `label_reread` in the
  cursor of its entity while it runs, so a stop resumes it. The last page
  of a read with the mark takes the entity off the list. The `reread` list
  of the field rules stays apart, so a read of that list cannot clear this
  entry. One read that both lists want counts for both.
- **A label read and the contact roles** (review round 2). A label read
  changes no contact role, and no admin chooses its cost. On the credit
  floor, one role call for each deal costs days of budget. So a label read
  queues a role call only for a deal that an incremental read would list.
  That is a deal with `Modified_Time` at or after the cursor of the entity.
  The read moves the cursor past that deal, so no later read lists it. A
  read for a rule, a read after a hold and a walk still queue each deal.
- **A read that stopped** (review round 2). A read for a rule or a label
  read can stop on its budget at page N. Those pages used the old row
  names. When the check fires in a later run, that read starts over from
  page 1. It still counts for each rule on the list, it still queues each
  deal for a rule, and the mark `recovering` stays. A resumed read with no
  mark goes on and clears nothing, so the next run starts the label read.
  A label read that stopped goes on from its page when the check does not
  fire, unless its cursor holds the restart below.
- **The saved restart** (task #1117). A run can stop after the check and
  before the next page of the read. The check writes `label_restart` into
  the cursor of its own entity, in the transaction of the rename. It writes
  the key only when the read of that entity is in progress. The next run
  then starts a read for a rule or a label read from page 1. The first page
  of that read writes a new cursor state, so the key goes.
- **The step order.** Each run reads the picklists before discovery writes
  the pipelines (`_execute`). `_pipeline_stage_status` matches a stage by the
  Zoho id first. So a run whose picklist read fails still puts each place on
  the `ext_id` row.
- **The Zoho writer.** `sync_zoho.build_payload` sends the stage name to Zoho
  as `Stage` and `Lead_Status`. No loop and no route reach it (CRM-Z9). It is
  not changed. CRM-Z9 must check that Zoho takes the label before it opens.
- **The switch.** `cutover.fold_cutover_overlay` uses the name only to order
  ties and to choose a colour by keyword, as the Mirror board does. It needs
  no change.

**Verification.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_crm_stage_labels_r8.py tests/unit/test_crm_stage_overlay_r8.py tests/unit/test_crm_mirror_readonly.py tests/unit/test_crm_upsert_from_source_fence.py tests/unit/test_crm_pipelines_r8.py tests/unit/test_crm_discovery.py tests/unit/test_crm_migration.py tests/unit/test_crm_reports.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

### 20.7 CRM-C4: Field studio, Native mode

**Audit (2026-10-13).** The spec auditor gave NO-GO. The owner decided each
finding, and this section holds the result. C4 became three slices, and each
has its own done-whens: CRM-C4a (the backend), CRM-C4b (the record UI) and
CRM-C4c (the studio UI). §20.3 gives the order. The anchors below come from a
measurement at `be8a5db7e`.

**Audit (2026-10-14).** The spec auditor gave NO-GO to C4b and to C4c. The
owner decided each finding. A new prelude slice, CRM-C4p, now holds the
client parts that both slices need. So C4 is four slices. The C4p, C4b and
C4c anchors come from the trunk at `3fe3349f3` and from `crm-c4a` at
`cf4d6a9c4`.

**Supersedes CRM-S6.** CRM-C4 supersedes CRM-S6, "Custom fields editor"
(§6 and §18.5). Do not dispatch CRM-S6.

**Gate.** AGENT-SAFE. The write routes sit behind the new flag
`CRM_FIELD_STUDIO_ORGS` in `routes/crm/flags.py`. It has the grammar of
`CRM_MIRROR_ORGS` and ships empty. To turn it on is the gate
`enforcement-flip`. Name the flag and the box in the same message.

**Which entities.** Leads, Contacts, Companies and Deals. Native mode has no
generic module, because `crm_module_records` has no native writer (§18.7).

**Migration 260 (expand only, R6).** 256 is CRM-C7, merged, and 257 is
CRM-C3.

- New table `crm_field_sections`: `id`, `organization_id`, `entity`,
  `label`, `position`, `created_at` and `updated_at`. It takes the tenant
  shape of `251_crm_module_records.sql`: an inline `REFERENCES` before
  `DEFAULT`, FORCE RLS, and one policy with USING and WITH CHECK.
- Seven new columns on `crm_field_defs`:
  - `section_id UUID NULL`, with `ON DELETE SET NULL`.
  - `required BOOLEAN NOT NULL DEFAULT false`.
  - `help_text TEXT NULL` and `default_value JSONB NULL`.
  - `lookup_target TEXT NULL`.
  - `is_system BOOLEAN NOT NULL DEFAULT false`.
  - `retired_at TIMESTAMPTZ NULL`.
- A field that the studio writes has `source = 'metorite'`. The sync writes
  `'zoho'`. The `source` column exists, so this needs no DDL.
- `_FIELD_DEF_SQL` of the sync (`crm_sync/engine.py:1712`) names none of the
  seven columns, so the sync leaves them alone. Item 13 adds a guard to its
  conflict update.

**Scope.**

1. **The types.** The record stores a value in `custom`, under the field
   `key`.

   | Studio label | Type word |
   |---|---|
   | Text, Long text | `text`, `textarea` |
   | Whole number, Decimal, Percent | `number`, `decimal`, `percent` |
   | Currency | `currency` |
   | Date, Date and time | `date`, `datetime` |
   | Checkbox | `boolean` |
   | Email, Phone, URL | `email`, `phone`, `url` |
   | Picklist, Multi-select | `select`, `multiselect` |
   | Lookup | `lookup`, with `lookup_target` (item 8) |

   `decimal` and `percent` are new words. In `mapping._FIELD_TYPES`
   (`crm_sources/zoho/mapping.py:786`), Zoho `double` becomes `decimal` and
   `percent` becomes `percent`. The next sync updates the mirrored rows.
   `app/crm/lib/fields.ts` draws both words.

   **The same change extends `_RULE_COLUMN_TYPES`** (`mapping.py:574-582`).
   `decimal` and `percent` get the column types of `number`. Without this,
   an approved CRM-Q7a rule on a `double` or `percent` field goes
   `type_mismatch` after the next sync.
2. **The key.** At create, the gateway makes `key` from the label. It uses
   `a-z`, `0-9` and `_`, at most 40 characters, with `_2` on a clash. A key
   never equals a fixed column. The validator also refuses `order`, `layout`
   and `restore`, because they are route words (item 4). The key never
   changes, and a rename changes `label` only.
3. **System fields.** `core.SYSTEM_FIELDS` lists the fixed columns of each
   entity, with a label and a type. The studio shows them beside the custom
   fields. An admin may change their label, order, section and `visible`.
   The first such edit writes a row with `is_system = true`. The studio
   cannot delete or retype a system field. A field that the gateway needs stays
   required, such as a deal name.
4. **The routes.** A new `routes/crm/field_studio.py`. Only an admin calls
   them.
   - `POST /crm/fields/{entity}` creates a field.
   - `PATCH /crm/fields/{entity}/{key}` changes `label`, `section_id`,
     `required`, `help_text`, `default_value`, `visible`, the options,
     `type` and `lookup_target`. A `type` change follows the matrix of item
     9. A `lookup_target` follows item 8.
   - `PUT /crm/field-layout/{entity}` sets the order of the sections and the
     order of the fields in each. One body holds both, and one transaction
     writes it. A `PATCH /crm/fields/{entity}/order` route would collide
     with `/{key}`, so it does not exist.
   - `POST`, `PATCH` and `DELETE /crm/field-sections/{entity}` manage the
     sections. A delete moves its fields to no section.
   - `DELETE /crm/fields/{entity}/{key}` retires the field. It sets
     `retired_at`, and it keeps each value in `custom`. It keeps `visible`
     as it was (review round 1, 2026-10-13). Each reader hides a retired
     field by `retired_at`.
   - `POST /crm/fields/{entity}/{key}/restore` brings a retired field back.
     It clears `retired_at`. The field shows again with the visibility
     that it had before the retire.
5. **The custom write path.** It is new. `LeadIn` (`routes/crm/core.py:289`),
   `DealIn` (`:345`), `ContactIn` (`:242`) and `OrganizationIn` (`:208`)
   have no `custom`. `update_row` (`core.py:1798`) writes each column whole,
   so a `custom` value replaces the whole object today.
   - A create and a PATCH take `custom` as a partial map of key to value.
   - The write merges per key, with jsonb `||`. A JSON `null` removes that
     key.
   - A write never touches a key that it does not name. So the stored value
     of a retired field stays.
   - A write that names a retired key gives 422: "<label> is retired.
     Restore it to write a value." The stored value does not change.
   - The gateway checks each value against the type of its field. A bad
     value gives 422, and the detail names the field label.
   - A create enforces "required". A PATCH enforces it only when it sets the
     key to `null` or to an empty value.
   - On create, a field with a `default_value` fills an absent key.
   - The same rules apply to leads, deals, contacts and organizations.
6. **Picklist options.** Add, rename, reorder and retire.
   - A new option takes a `value` that is a slug of its label. The `value`
     is unique in the field, and a suffix `-2`, `-3` resolves a clash.
   - The `value` never changes after create. A rename changes `label` only.
   - A retire adds `"retired": true`. A record keeps a retired value and
     shows it. The pickers hide a retired option.
7. **Multi-select.** The stored value is a JSON array of option `value`
   strings. The custom filter (`core.py:1181`) already reads this shape.
8. **Lookup.**
   - In Native mode, `lookup_target` is one of the entity slugs `leads`,
     `contacts`, `organizations` or `deals`. A `module:<ApiName>` target is
     for Mirror mode only, and it waits for CRM-C5.
   - The stored value is `{"id": "<uuid>", "name": "<label at write time>"}`.
     The readers find the live name by `id`. `lookupName`
     (`app/crm/lib/fields.ts:120` on `crm-c4a`) already reads `{name, id}`.
   - An `id` of a record in another org gives 422.
9. **The type change matrix.** The gateway allows a change only when each
   stored value stays valid. Any other change gives 422 `field_type_change`.

   | From | Allowed to |
   |---|---|
   | `text` | `textarea` |
   | `number` | `decimal`, `currency`, `percent` |
   | `decimal`, `percent`, `currency` | Each other |
   | `select` | `multiselect`. A value becomes a list of one, in one transaction |
   | `email`, `phone` | `text` |
   | `url` | `textarea`, because a URL can hold more than 255 characters (review round 1, 2026-10-13) |
   | Any other | None |

10. **Mode guard.** `crm_field_sections` and `crm_field_defs` join
    `MIRROR_SETTINGS_TABLES`. So each studio route gives 409 in Mirror mode
    until CRM-C5. The sync writes with raw SQL and does not call the guard.
11. **System rows and retired fields in the readers.** Five readers list the
    custom keys. Each one leaves out the rows with `is_system = true`:
    - `_FIELDS_SQL` (`routes/crm/fields.py:31`), except under `?layout=1`.
    - the custom filter (`routes/crm/core.py:1161`).
    - `_FIELD_SQL` (`routes/crm/field_rules.py:81`).
    - `crm_list_fields` (`packages/acb_skills/acb_skills/crm_tools.py:460`).
    - `fieldRows` (`app/crm/lib/fields.ts:286` on `crm-c4a`).

    A retired key has these rules:
    - The custom filter (`core.py:1161`) refuses it with 422.
    - The CSV export leaves it out of its columns.
    - The saved-view column picker (`pickable`, `lib/fields.ts:370` on
      `crm-c4a`) leaves it out.
    - `crm_list_fields` marks it "retired".
12. **One layout, read everywhere.** `GET /crm/fields/{entity}?layout=1`
    returns the sections, the system fields and the custom fields in order.
    Five places read the layout:
    - the create and edit forms.
    - the Fields tab of the record page (CRM-X4).
    - the Columns control (CRM-Q4) and the filter bar (CRM-Q8).
    - the CSV export.

    **The Fields tab draws the layout.** Today the `fields` part of
    `FieldsPanel.tsx` (`:242`) lists the custom keys that the record holds.
    - It draws each section in order, with the system and custom fields in
      it.
    - It shows each visible field, also a field with no value. So a member
      can edit a new field on the record page. Today `fieldRows`
      (`lib/fields.ts:296` on `crm-c4a`) shows only the keys that the record
      holds.
    - The Overview tab keeps its summary facts.
13. **The mode switch.** A Native field and a Zoho field can have the same
    key.
    - The conflict update of `_FIELD_DEF_SQL` (`engine.py:1712`) gets
      `WHERE crm_field_defs.source IS DISTINCT FROM 'metorite'`. So the
      sync never updates a Metorite field row.
    - Start over (`routes/crm/settings.py:241`, CRM-X0) deletes the
      `source = 'zoho'` rows today. It also deletes the `source = 'metorite'`
      rows, because start over deletes the records too.
14. **The Fields section** (CRM-C1) is the studio for an admin of a Native
    org with the flag on. The section is for an admin only
    (`settingsSections.ts:46`, `PipelineSettings.tsx:296`), so a member
    never sees it. An admin in every
    other case sees the read-only `FieldsCard` of today. That includes an
    admin with the flag off, and an admin of a Mirror org (owner,
    2026-10-14).

**Non-goals.** Formula, rollup, auto-number, file and user-lookup fields.
Field permissions for each role. Field history (CRM-S10). A layout for each
pipeline. A Zoho write (CRM-C5).

#### CRM-C4a: the backend

**Starts now.** It edits no file of CRM-C1.

**Scope.**

- Migration 260 and the flag `CRM_FIELD_STUDIO_ORGS`.
- `field_studio.py` and `core.SYSTEM_FIELDS` (items 3 and 4).
- The custom write path (item 5), with the rules of items 6, 7 and 8.
- The `?layout=1` read (item 12) and the five reader filters (item 11).
- The `_FIELD_TYPES` and `_RULE_COLUMN_TYPES` change (item 1).
- Restore, the field layout route and the mode-switch guard (items 4
  and 13).

**Files.** `infra/postgres/260_crm_field_studio.sql` (new),
`routes/crm/field_studio.py` (new), `routes/crm/fields.py`, `core.py`,
`records.py`, `flags.py`, `export.py`, `field_rules.py`, `settings.py`,
`crm_sync/engine.py`, `crm_sources/zoho/mapping.py`,
`packages/acb_skills/acb_skills/crm_tools.py`, `app/crm/lib/fields.ts` (the
reader filter only) and the fences below.

**Done when.**

1. An R8 test creates a field of each type. It renames, orders, sections,
   hides, retires and restores each one. The values in `custom` survive
   each step, and org B sees none of it.
2. The same test walks the type matrix. A refused change gives 422 and
   changes no row.
3. A required custom field makes `POST /crm/deals` give 422 with its label.
   A PATCH that sets it to `null` gives 422. A PATCH that does not name it
   passes. A default value fills a new deal.
4. An R8 test PATCHes one key of `custom`. The other keys stay, and the
   value of a retired field stays. A JSON `null` removes its key. The test
   runs for leads, deals, contacts and organizations.
5. A bad value for a type gives 422 that names the field label.
6. A write that names a retired key gives 422 with "<label> is retired.
   Restore it to write a value." The stored value stays the same.
7. A lookup write stores `{"id", "name"}`. An `id` from org B gives 422. A
   `module:<ApiName>` target in Native mode gives 422.
8. A multi-select write stores a JSON array of option values. The custom
   filter finds the record by one of them.
9. A new option takes a slug `value`, with `-2` on a clash. A rename keeps
   the `value`.
10. `PUT /crm/field-layout/{entity}` sets the section order and the field
    order in one transaction. The key validator refuses `order`, `layout`
    and `restore`.
11. Each of the five readers of item 11 leaves out an `is_system` row. The
    custom filter refuses a retired key with 422. The export leaves it out.
    `crm_list_fields` marks it "retired".
12. An R8 case: an approved CRM-Q7a rule on a Zoho `double` field survives
    the `_FIELD_TYPES` change. Its status is not `type_mismatch`.
13. An R8 case: a sync over a key that a `source = 'metorite'` row holds
    leaves that row unchanged. Start over deletes the `metorite` rows.
14. Each route gives 403 for a member who is not an admin. It gives 404 for
    an org that the flag does not allow, and 409 in Mirror mode.
15. A sync over a Mirror org leaves the seven new columns unchanged.

**Fences.** `tests/unit/test_crm_field_studio_r8.py` (new, R8, `_DB_GATE`),
`tests/unit/test_crm_field_studio.py` (new, the key rule and the matrix),
`tests/unit/test_crm_field_rules.py`, `tests/unit/test_crm_field_rules_r8.py`,
`tests/unit/test_crm_mirror_readonly.py` and
`tests/unit/test_tenant_coverage.py`.

**Verification.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_crm_field_studio_r8.py tests/unit/test_crm_field_studio.py tests/unit/test_crm_fields_r8.py tests/unit/test_crm_field_rules.py tests/unit/test_crm_field_rules_r8.py tests/unit/test_crm_export.py tests/unit/test_crm_mirror_readonly.py tests/unit/test_tenant_coverage.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

**Built as (2026-10-13, branch `crm-c4a`).** 🔨 BUILT, not merged. Migration
260 holds `crm_field_sections` and the seven columns. The flag
`CRM_FIELD_STUDIO_ORGS` ships empty.

- **The section routes.** A `PATCH` or a `DELETE` of a section names its id:
  `/crm/field-sections/{entity}/{section_id}`. A delete clears `section_id`
  on its fields first, in the same transaction.
- **The key.** A label that gives a route word, a fixed column or a taken key
  gets a number. So the label "Order" gets the key `order_2`. A taken key in
  another case counts as a clash.
- **System fields.** `core.SYSTEM_FIELDS` lists 17 lead, 14 deal, 10 contact
  and 10 company columns. A system field takes a new label, section, order or
  `visible` only. A system field that the gateway needs stays visible.
- **The layout body.** It names each section once. It names each system field
  and each live custom field once. A retired field can stay out, and it keeps
  its place. Any other body gives 422 and writes nothing.
- **A retired key.** A record write that names a retired key gives 422 with
  the message "<label> is retired. Restore it to write a value." The stored
  value does not change. A studio `PATCH` of a retired field also gives 422.
- **An empty value.** A `PATCH` that sends `null`, a blank string or an empty
  list removes the key. A required field refuses each of them.
- **Options and targets.** An option leaves the list only with
  `retired: true`. A list that leaves out an option gives 422
  `option_removed`. A change of `lookup_target` gives 422 while a record holds
  a value for the key.
- **The default value.** Each read casts `default_value` to text. Psycopg
  gives a scalar jsonb as the value, and asyncpg gives it as JSON text. Without
  the cast, the text default "007" reads as a number under one of them.
- **The export.** The CSV adds a column for each custom field that is not
  retired, in the order of the layout, after the fixed columns. A lookup
  gives its name. A list of options joins with `; `.
- **The field definitions in a sync.** Only an import or a reconcile writes
  them. So "the next sync" in item 1 means the next import or reconcile.
- **Two anchors moved.** Item 13 names `settings.py:241` as the start over.
  That line is the change of setup (CRM-U5b). Now it also deletes the
  `metorite` fields and the sections. The start over (`core.RESET_TABLES`)
  already deleted every field row, and now it also deletes the sections.
- **Not in this slice.** The field map of a conversion is CRM-C6.

**Review round 1 (2026-10-13).** The owner decided item 1 below. The
coordinator decided the rest.

1. **"Required" binds a member write only.** A system writer fills the
   defaults and skips "required". `create_record` and `custom_for_create`
   take `system=True`, and the auto-lead step passes it.
2. **A conversion fills the defaults.** The new contact, company and deal
   each get the custom defaults, and "required" does not stop a conversion.
3. **Numbers.** A value of 10^15 or more gives 422. A JSON integer that is
   too big for a float also gives 422, not 500.
4. **Dates.** A date takes `YYYY-MM-DD` only, and a datetime takes the plain
   ISO form with `Z` or an offset. The record stores `isoformat()`.
5. **The matrix.** A `url` changes to `textarea`, not to `text` (item 9).
6. **RLS fence.** `test_crm_field_studio.py` reads migration 260. It
   requires ENABLE, FORCE and one policy with USING and WITH CHECK on
   `crm_field_sections`. The R8 fixture applies the generated policies, so
   the database alone cannot see a lost block.
7. **The export.** A picklist value exports as its option label. A hidden
   field is left out. A Mirror org keeps its Zoho custom columns.
8. **Restore.** A retire keeps `visible`, so a restore gives the field back
   with the visibility that it had.
9. **Saved views.** `GET /crm/views` leaves out a custom filter on a retired
   key and names the key in `skipped_filters`. The stored view keeps the
   key, so a restore brings the filter back. A list request that names a
   retired key still gives 422.

**The C4b and C4c audit (2026-10-13).** Two gaps moved into C4a.

- **The flag on the layout.** `GET /crm/fields/{entity}?layout=1` carries
  `studio` and `studio_admin`. `studio` is true when the flag allows the
  org. `studio_admin` also needs `admin:access:manage` and Native mode.
- **The live name of a lookup** (item 8). A record read and a list read give
  each lookup value the current name of its target. One tenant-bound query
  runs for each target entity. A target that is gone, or in another org,
  keeps the stored name and gets `"missing": true`.

**Fences.** `test_crm_field_studio_r8.py` (27 cases, R8),
`test_crm_field_studio.py`, `test_crm_mirror_readonly.py` (the studio
tables and the scan of the seven columns), `test_crm_fields.py`,
`test_crm_kill_switch.py` and `crmQ4.test.ts`.

#### CRM-C4p: the shared client

**Follows CRM-C4a.** Cut the branch from the trunk after C4a merges. C4b and
C4c both use what C4p builds. So C4p merges before either of them starts.

**What C4p reads from C4a.** The C4a fix round adds two facts (owner,
2026-10-14). The `crm-c4a` worktree holds them, but commit `cf4d6a9c4` does
not. At dispatch, read the merged `routes/crm/fields.py` and
`field_studio.py`. If one fact is absent, C4p is NO-GO.

- `GET /crm/fields/{entity}?layout=1` returns two booleans. `studio` is true
  when `CRM_FIELD_STUDIO_ORGS` allows the org. `studio_admin` is true only
  when the flag allows the org, the caller is an admin, and the mode is
  Native (`studio_flags` in `fields.py`).
- A record read gives each lookup value the live name of its target
  (`attach_lookup_names` in `field_studio.py`). A target that is gone, or
  that row-level security hides, keeps its stored name and gets
  `"missing": true`.

**Scope.**

1. **The layout type.** A new `lib/fieldLayout.ts` holds `FieldLayout` and
   `FieldSection`. They have the shape of `FieldLayout` in `fields.py`
   (`:110` on `crm-c4a`) and the two booleans. `FieldDef` in `lib/fields.ts`
   gets `section_id`, `required`, `help_text`, `default_value` and
   `lookup_target`.
2. **The read.** `api.getFieldLayout(entity)` calls
   `GET /crm/fields/{entity}?layout=1`.
3. **The hook.** `useFieldLayout(entity)` goes in `lib/useCrmMode.ts`,
   beside `useFieldDefs` (`:259`). It returns the layout, `loading` and
   `refresh`. A failed read gives `null`, and the caller then draws the view
   of today.
4. **The field of a refusal.** `CrmError` (`api.ts:47`) gets `field`. It is
   the `field` key of an object `detail`. C4a sends it with each refused
   value (`_unprocessable`, `field_studio.py:155` on `crm-c4a`).
5. **One way to call the gateway.** C4p exports `call` from `api.ts`
   (`:62`). Before C4p it is a private function. C4c calls the studio routes
   through it. A second `fetch` path is a defect.
6. **`FieldInput`.** A new `components/FieldInput.tsx`. It takes a
   `FieldDef`, a value, `onChange`, `error` and `locked`. It draws the input
   of the type from the table below, and it shows `error` under the input.
7. **The client check.** `checkValue` in `lib/fieldLayout.ts` runs before
   each save. It mirrors the server limits, so the gateway seldom gets a bad
   value. The gateway stays the authority.
8. **The empty value.** A field with no value reads "—". Precedent:
   `FieldsPanel.tsx:348` and `fieldText` in `lib/fields.ts`.
9. **The Mirror lock.** With `locked` set, `FieldInput` draws the value read
   only, with `LOCK_TIP`. Precedent: `FieldsPanel.tsx:359`. A Mirror record
   stays locked until CRM-C5.
10. **The read of a value.** `formatField` in `lib/fields.ts` changes for
    three types. A picklist and a multi-select show the option label, also
    for a retired option. Today they show the stored `value`. A lookup with
    `"missing": true` shows its stored name and the note "missing".
11. **The primitives.** `FieldInput` uses `Input`, `Textarea` and `Select`
    (`components/ui/Input.tsx`), `SelectButton` and `Checkbox`. It draws no
    raw control. The `crmX4.test.ts` fence (`:51`) refuses a raw `<input>`,
    `<textarea>` or `<select>` under `app/crm`.

**The input of each type.** The client check mirrors `field_studio.py` on
`crm-c4a` (the limits at `:127-134`, the patterns at `:137-143`, the checks
at `:374-467`). The Read column is what `formatField` shows.

| Type | Primitive | Client check | Read |
|---|---|---|---|
| `text` | `Input` | At most 255 characters (`TEXT_MAX`) | The text |
| `textarea` | `Textarea` | At most 32 000 characters (`TEXTAREA_MAX`) | The text, with its line breaks |
| `number` | `Input`, `inputMode="text"` | A whole number, and its size is less than 10^15 (`NUMBER_LIMIT`) | The number, with `en-IN` groups |
| `decimal` | `Input`, `inputMode="text"` | A finite number, and its size is less than 10^15 | The number, with `en-IN` groups |
| `currency` | `Input`, `inputMode="text"` | The check of `decimal` | `money()` |
| `percent` | `Input`, `inputMode="text"` | The check of `decimal` | The number and "%" |
| `date` | `Input`, `type="date"` | `YYYY-MM-DD`, and a real day | `shortDate()` |
| `datetime` | `Input`, `type="datetime-local"` | A real date and time. The client sends `toISOString()`, which has the `Z` that the server needs | `dateTime()`, in local time |
| `boolean` | `Checkbox` | `true` or `false` | "Yes" or "No" |
| `email` | `Input`, `type="email"` | At most 254 characters (`EMAIL_MAX`), and `isEmail` | A `mailto:` link |
| `phone` | `Input`, `type="tel"` | At most 40 characters (`PHONE_MAX`), 4 digits or more, and the pattern of `_PHONE_RE` | A `tel:` link from 6 digits (`TEL_MIN_DIGITS`). A shorter value is text |
| `url` | `Input`, `type="url"` | At most 2048 characters (`URL_MAX`), and `safeHref` | A link |
| `select` | `SelectButton` | One active option, or the option that the record holds | The option label |
| `multiselect` | One `Checkbox` for each option | A list of active options and held options, with no repeat | One chip for each option label |
| `lookup` | `Input` for the search, and `SelectButton` for the hits | A record of `lookup_target`, from the search | The live name. A missing target shows the stored name and "missing" |

- **A number is a JSON number.** The client sends a number, never text.
  `_is_number` (`field_studio.py:353`) refuses a string.
- **The lookup search.** The picker calls
  `api.listRecords(lookup_target, {q, page_size: 10})`. That is the `?q=`
  list search of CRM-X1 (`records.py:99`). The picker stores `{id, name}`
  of the chosen record, and the gateway checks the `id` again.
- **A retired option.** No picker offers it. A record that holds one shows
  it, and its input keeps it as a choice. The gateway allows a held value
  (`_select`, `field_studio.py:449`).

**Files.** `app/crm/lib/fieldLayout.ts` (new),
`app/crm/components/FieldInput.tsx` (new), `app/crm/lib/api.ts`
(`getFieldLayout`, `CrmError.field` and the `call` export only),
`app/crm/lib/useCrmMode.ts` (`useFieldLayout` only), `app/crm/lib/fields.ts`
(`FieldDef` and `formatField` only), `app/crm/components/crmC4p.test.ts`
(new) and `tests/unit/test_crm_field_input_parity.py` (new).

**Done when.**

1. `crmC4p.test.ts` draws `FieldInput` for each of the 15 types. Each one
   draws the primitive of its row in the table.
2. For each type, the client check passes a good value and refuses a bad
   one. The test hits each limit: 255, 32 000, 10^15, 254, 40 and 2048.
3. A `datetime` input sends a value with `Z`. A `number` input sends a JSON
   number.
4. An empty value reads "—". A `locked` input draws no control, and it
   shows `LOCK_TIP`.
5. `formatField` shows the option label of a picklist and a multi-select,
   also for a retired option. A missing lookup shows its stored name and
   "missing".
6. `useFieldLayout` returns `studio`, `studio_admin`, the sections and the
   fields. A failed read gives `null`.
7. A 422 with an object `detail` gives a `CrmError` with its `field`.
8. `test_crm_field_input_parity.py` reads the limits and the type list from
   `lib/fieldLayout.ts`. It compares them with `TEXT_MAX`, `TEXTAREA_MAX`,
   `NUMBER_LIMIT`, `EMAIL_MAX`, `PHONE_MAX`, `URL_MAX` and `FIELD_TYPES` of
   `field_studio.py`. A change on one side only turns it red.
9. `crmX4.test.ts` stays green, so `FieldInput.tsx` holds no raw control.

**Fences.** `app/crm/components/crmC4p.test.ts` (new),
`tests/unit/test_crm_field_input_parity.py` (new, the limits and the type
list), `app/crm/components/crmX4.test.ts` and
`app/crm/components/crmQ4.test.ts`.

**Verification.**

```bash
uv run pytest tests/unit/test_crm_field_input_parity.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

**Built as (2026-10-14, branch `crm-c4p`).** 🔨 BUILT, not merged. No
migration, no flag and no new surface.

- **The files.** `lib/fieldLayout.ts` holds the layout type, `checkValue`,
  `toWire` and `fromWire`. `components/FieldInput.tsx` draws the input.
  `api.ts` exports `call` and adds `getFieldLayout`. `useCrmMode.ts` adds
  `useFieldLayout` and its read, `readFieldLayout`.
- **The length.** `checkValue` counts code points (`[...s].length`), as
  Python `len` does. JS `.length` counts UTF-16 units.
- **The year.** A date and a datetime keep the year in 1..9999.
  `toISOString()` can give `+010000-…` or `0000-…`, and the gateway refuses
  both.
- **The phone.** `PHONE_RE` is the text of `_PHONE_RE`, with its extension
  group. `ONE_NUMBER` in `fields.ts` stays the rule of a `tel:` link.
- **The value of an edit.** `toWire` changes the text of an input into the
  JSON value. A blank text gives `null`. A number type gives a JSON number,
  and a text that is not a number stays text, so the check refuses it. A
  `datetime` gives `toISOString()`.
- **The options.** `fieldOptions` in `fields.ts` reads the options with the
  retired flag. `formatField` and `FieldInput` use it. `optionsOf` in
  `filterBar.ts` does not change, because C4b owns that file.
- **A missing lookup** reads "<name> (missing)". `LOOKUP_MISSING` holds the
  word.
- **A multi-select.** The client check refuses a repeat, and the gateway
  removes a repeat. A cleared multi-select sends `null`.
- **The tests.** The node runner cannot run a hook. So `crmC4p.test.ts` tests
  `readFieldLayout` against a stubbed `fetch`. It tests an edit through
  `toWire`, and a source check proves that each text edit calls it.
- **The parity fence.** `test_crm_field_input_parity.py` reads the six
  limits, `FIELD_TYPES` and `LOOKUP_TARGETS` as literals. It runs the five
  patterns of both sides on one table of samples. It compiles the TypeScript
  patterns with `re.ASCII`, because JS `\d` matches only ASCII digits.

**Review round 1 (2026-10-14).** The coordinator decided each item.

1. **Commas (P1).** `toWire` removes the commas of a Western grouping
   (`1,234.5`) or an Indian grouping (`12,34,567`) only. Any other comma
   stays in the text, so "1,5" never saves as 15. `checkValue` then gives
   "Use a dot for decimals."
2. **A failed re-read.** `readFieldLayout` throws on a failure.
   `useCachedResource` then keeps the last good layout, and
   `useFieldLayout` gives the message in `error`.
3. **The error belongs to its control.** Each control names the help text
   and the error in `aria-describedby`, and it sets `aria-invalid`.
   `SelectButton` takes an optional `id`, `describedBy` and `invalid`. The
   multi-select is a `role="group"` with `aria-labelledby`.
4. **The keyboard.** The four number types use `inputMode="text"`, because
   the numeric keypad of iOS has no minus key.
5. **A boolean.** A boolean has no empty state in a form. `formValue` gives
   the stored value, else the default, else `false`. C4b sends that value,
   so a required boolean that nobody ticks saves as `false`.
6. **What a picker sends.** `toggleOption` gives an array of option values,
   and `pickLookup` gives the `{id, name}` of the hit. A failed search shows
   "Search failed".
7. **The shared cases.** `tests/fixtures/crm_field_check_cases.json` holds
   date, datetime and phone cases. The parity test runs `field_studio` on
   it, and `crmC4p.test.ts` runs `checkValue` on it. It found one drift: Python
   takes an offset such as `+00:99`, so the client now takes an offset
   strictly inside one day. The parity test also fences `PHONE_MIN_DIGITS`.
8. **A missing lookup is a C4b duty.** A form sends only the keys that
   changed. So a lookup with `"missing": true` that the member does not
   touch never reaches a save, and the gateway never checks its old id again.

#### CRM-C4b: the record UI

**Follows CRM-C4p.** Cut the branch from the trunk after C4p merges. It may
run beside C4c. It reads the layout through `useFieldLayout`, and it draws
each custom value with `FieldInput`. It writes through the C4a custom write
path.

**Dark by default.** Each C4b change draws only when the layout says
`studio`. With `studio` false, each surface stays as it is today. The 422
rule (Scope item 4) is the one exception, and it holds in every case.

**Scope.**

1. The create and edit forms (items 5 to 8).
2. The Fields tab by layout (item 12).
3. The Columns control, and the filter bar for custom fields.
4. **The 422 rule.** A form stays open after a refused save. It shows the
   server `message` beside the field that `detail.field` names. A refusal
   with no `field` shows at the top of the form. Today the create modal
   closes on each result: `page.tsx:1185` calls `setCreating(null)` after
   `store.createRecord`. C4b closes it only when the save returns an id.
5. **The filter bar** (owner, 2026-10-14). Today it offers picklist custom
   fields only (`picklistDefs`, `filterBar.ts:151`). C4b adds more types.
   It uses only the operators of the CRM-Q8 custom filter (`extra_filters`,
   `core.py:1208` on `crm-c4a`). There are two operators, and neither is a
   range:
   - `custom.<key>=<value>`. The text of the stored value equals `<value>`.
     For an array, the array holds `<value>`.
   - `custom.<key>.in=a,b`. The value is one of the list. For an array, the
     array holds one of the list.

   | Type | The filter | The query |
   |---|---|---|
   | `select`, `multiselect` | Any of the active options, as today | `custom.<key>.in` |
   | `boolean` | Yes or No | `custom.<key>.in=true` or `.in=false` |
   | `number`, `decimal`, `currency` | Equal to one number | `custom.<key>.in=` and `String(Number(text))` |
   | `date` | Equal to one day | `custom.<key>.in=YYYY-MM-DD` |

   The re-audit (2026-10-14, fix B) chose `custom.<key>.in` with one value
   for each row. The existing `extraQuery` (`lib/filters.ts`) sends it, and
   the gateway matches one value of `.in` as it matches `=`.

   - The number query matches the text that Postgres gives for a JSON
     number that the client wrote.
   - "No" does not find a record that holds no value for the key. The
     control says so in a hint.
   - A range on a number or a date needs a new gateway operator. It is not
     in C4b. It is a follow-up.

**Files.**

- `app/crm/components/QuickCreateModal.tsx`, `FieldsPanel.tsx`,
  `RecordSheet.tsx` and `FilterBar.tsx`.
- `app/crm/components/RecordList.tsx:155-317`, the Columns control. The
  state and the button are at `:155-185`, and `ColumnChooser` is at
  `:275-317`.
- `app/crm/lib/fields.ts` (`fieldRows` and `pickable`) and
  `app/crm/lib/filterBar.ts`.
- `app/crm/lib/api.ts` and `app/crm/lib/useCrmMode.ts` (owner,
  2026-10-14). C4c edits neither of them.
- `app/crm/lib/store.ts`, in `createRecord` (`:602`) and `patchRecord`
  (`:576`) only. Today they keep only the message of a refusal. The form
  needs the `field` of the `CrmError` too.
- `app/crm/page.tsx`, the create modal hunk at `:1177-1188` only.
- `app/crm/components/crmC4b.test.ts` (new).

**Not `lib/columns.ts`.** It is the list of fixed columns that
`test_crm_export.py` parses. The custom columns of a list come from
`pickable` (`RecordList.tsx:164`). The CSV custom columns are C4a's
(`export.py`). So C4b does not change `columns.ts`.

**Done when.**

1. With `studio` true, the create form shows each visible custom field of
   the layout through `FieldInput`, in section order. A required field with
   no value blocks the save, except a boolean. A default fills its input.
2. An edit sends `custom` as a partial map that holds only the changed key.
   A cleared value sends a JSON `null`.
3. The lookup input searches the `lookup_target` entity only, through
   `?q=`. It writes `{"id", "name"}`, and the record shows the live name.
4. The multi-select input writes a JSON array of option values. A retired
   option shows on a record that holds it, and no picker offers it.
5. With `studio` true, the Fields tab draws each section in order. It shows
   a visible field with no value as "—", and a member can edit it there. A
   Mirror record shows each field locked.
6. **Already true, so keep it true.** `pickable` leaves out a retired field
   and a system row (`pickable` in `lib/fields.ts`). `picklistDefs` reads
   `pickable` (`filterBar.ts:151`). So the Columns control and the filter
   bar offer no retired field today. A C4b test proves that each new filter
   type keeps this rule.
7. The filter bar offers the filters of Scope item 5. A test reads the query
   string of each row.
8. A refused create or edit keeps the form open. The server message shows
   beside the field that `detail.field` names, and the typed values stay.
9. With `studio` false, the forms, the Fields tab, the Columns control and
   the filter bar draw as today. A test proves it for each one.
10. The `visual-review` skill shows the form, the Fields tab and the filter
    bar. Check light mode, dark mode, compact density, a changed accent and
    phone width.
11. A record holds a lookup with `"missing": true`. An edit of another key
    sends no lookup key (re-audit, 2026-10-14).

**Fences.** `app/crm/components/crmC4b.test.ts` (new),
`app/crm/components/crmC4p.test.ts`, `app/crm/components/crmX4.test.ts` and
`tests/unit/test_crm_export.py`. The last one shows that `columns.ts` did not
change.

**Verification.**

```bash
uv run pytest tests/unit/test_crm_export.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

**Built as (2026-10-14, branch `crm-c4b`).** 🔨 BUILT, not merged. No
migration, no flag and no new route. The re-audit of 2026-10-14 gave four
binding fixes, and the items below record each one.

- **The files.** `lib/recordForm.ts` is new. It holds the rules of the two
  forms, because the spec named no home for them and `lib/` holds each pure
  rule of the CRM. `fields.ts` adds `layoutGroups`, `columnGroups` and
  `undefinedRows`. `filterBar.ts` adds `customFilters` and the filter
  values. The store keeps `refusal`, the message and the field of a refused
  create or edit. `api.ts` and `useCrmMode.ts` needed no change.
- **The sections.** The fields of no section come first, with no heading.
  Each section follows in the order of `position`. A `section_id` that the
  layout does not list counts as no section. A section with no field to show
  is left out.
- **The create form.** The fixed fields of today stay first, and the custom
  fields follow through `FieldInput`. A required field with no value keeps
  the Create button disabled. A boolean never blocks, because `formValue`
  gives it `false` (fix 3). A default that the member clears goes as `null`,
  because the gateway fills only an absent key.
- **The Fields tab.** Each field has an inline edit, as the Overview has. A
  save sends only its own key (fix 4). A system field that names another
  row reads only: the stage, the pipeline, the company, the lead and the
  lost reason. The tab shows the name of the stage and the company. It
  leaves out the other three, because an id means nothing to a member. A
  custom key with no definition follows the sections, read only.
- **The filters.** Each filter sends `custom.<key>.in` with one value through
  `extraQuery` (fix 2), and `lib/filters.ts` did not change. A number filter
  reads its text through `toWire`, so `1,20,000` gives `120000`. The "No"
  choice has the hint "A record with no value is not found." `optionsOf` now
  reads `fieldOptions` and leaves out a retired option (the C4p follow-up).
- **The 422 rule.** `page.tsx` closes the create modal only when the save
  returns an id. A refusal shows beside the field that it names, or at the
  top of the form. A form shows a refusal only after it sent a save.
- **The fences.** `crmC4b.test.ts` has 42 cases. Seven mutations turned it
  red: a boolean with no `formValue`, a lookup compared whole, a close
  before the guard in `page.tsx`, a retired option in `optionsOf`, a filter
  list without `pickable`, a filter bar that ignores `studio`, and a store
  that drops the field. One mutation stayed green. It removed the boolean
  clause of `missingRequired`, which no case reached, so the slice removed
  that clause.
- **The visual review.** A temporary page under `src/app` drew the Fields
  tab, the create form with each of the 15 types, and a list with three
  custom columns. Playwright took each one in dark mode, light mode, compact
  density, a changed accent and at 390 px. The builder then deleted the page.
- **Not in this slice.** A range on a number or a date needs a new gateway
  operator. The number filter matches a JSON number that the client wrote.
  A Zoho value such as `1500.0` gives other text, so it does not match
  `1500`.

**Review round 1 (2026-10-14).** The coordinator decided each item.

1. **The one deliberate flag-off change is the 422 rule.** A refused create
   keeps the form open also with `studio` off, because a form that closes
   loses what the member typed. Each other flag-off surface draws as the
   parent did. Fence: "the one deliberate flag-off change" in
   `crmC4b.test.ts`.
2. **The currency (P1).** A system `currency` field reads in
   `record.currency`, in the edit view and under the Mirror lock
   (`layoutValue`). A deal with no probability of its own shows "40% (from
   Proposal)", as the Overview does.
3. **An unset boolean.** A save of No or Yes on a record that holds no
   boolean sends the value. When nobody edits it, the field still reads "—".
4. **The keyboard.** The inline edit takes the focus. Enter saves, except in
   a long text and on a button, and Escape cancels (`editKey`). After a save
   or a cancel, the focus goes back to the Pencil button.
5. **Golden files.** `__fixtures__/c4b-flag-off/` holds the markup of the
   create form, the Fields tab, the list with the Columns chooser open and
   the filter bar. The parent commit `33b16848d` made each one.
   `crmC4bGolden.test.ts` draws the new code with `studio` false and with no
   layout, and compares. The mutation `layout ? layout : null` in
   `RecordList.tsx` turns it red.
6. **Two more fences.** The create form calls `onClose` only from Cancel and
   the Modal. A Mirror create draws each custom field locked and sends none.
7. **Notes.** Each section of the Columns control is a `role="group"` with
   its label. A multi-select value that no option has shows in the editor as
   a chip with "not an option" and a remove button.

The fences now hold 58 cases, and seven more mutations turned them red.

#### CRM-C4c: the studio UI

**Follows CRM-C1 and CRM-C4p.** Cut the branch from the trunk after C4p
merges. It may run beside C4b. It fills the `fields` settings section that
C1 makes.

**Where the code goes.** Put the new code in a new `lib/fieldStudio.ts` and
in new `components/FieldStudio*.tsx` files. Beyond those, C4c edits only
`FieldsCard.tsx`. `fieldStudio.ts` calls the studio routes through `call`
of `api.ts`. After each write, it calls `refresh` of `useFieldLayout`.

**Who sees the studio.** The `fields` section is for an admin only
(`settingsSections.ts:46`, `PipelineSettings.tsx:296`). So a member never
sees the studio. `FieldsCard` draws the studio when `studio_admin` is true.
In each other case, the admin sees the read-only `FieldsCard` of today.

**Scope.**

1. The studio of items 2, 3, 4, 6, 9 and 14.
2. **The type menu.** At create, it offers each of the 15 types. On a field
   that exists, it offers only the changes of the matrix (item 9). The
   client keeps the matrix as `TYPE_CHANGES` in `fieldStudio.ts`. A copy by
   hand goes stale, so a parity fence holds it to `TYPE_CHANGES` in
   `field_studio.py` (`:103` on the trunk after C4p).
3. **The lookup target.** A lookup create picks one of the four entity
   slugs: `leads`, `contacts`, `organizations` or `deals`
   (`NATIVE_LOOKUP_TARGETS`, `field_studio.py:119`). The studio offers no
   `module:<ApiName>` target. The gateway refuses a target change while a
   record holds a value, and the studio shows that message.
4. **Order by drag.** A section and a field move by HTML5 `draggable`.
   Precedent: the stage grid at `PipelineSettings.tsx:511`. A drop calls
   `PUT /crm/field-layout/{entity}` with the whole order in one body.
5. **The default editor.** It uses `FieldInput` from C4p. So a default takes
   the client check of its type. A lookup has no default
   (`field_studio.py:491`).
6. **The docstring.** `FieldsCard.tsx:9` names CRM-S6. C4c changes it to
   name CRM-C4.

**Files.** `app/crm/lib/fieldStudio.ts` (new),
`app/crm/components/FieldStudio*.tsx` (new), `app/crm/components/FieldsCard.tsx`,
`app/crm/components/crmC4.test.ts` (new) and
`tests/unit/test_crm_field_type_change_parity.py` (new).

**Done when.** Each case is in `crmC4.test.ts`, except where a case names
another file.

1. **Create.** The studio creates a field of each of the 15 types, with the
   type word of item 1. A lookup create sends one of the four slugs as
   `lookup_target`.
2. **Rename.** A rename sends `label` only, and the key stays.
3. **Reorder.** A drag of a field, also into another section, calls
   `PUT /crm/field-layout/{entity}`. The body holds the section order and
   the field order of each section.
4. **Sections.** The studio creates, renames, reorders and deletes a
   section. Before a delete, it says that the fields move to no section.
5. **Picklist options.** The option editor adds, renames, reorders and
   retires an option. A rename keeps the `value`. A retire sends
   `"retired": true` and keeps the option in the list. The gateway refuses
   a missing option with 422 `option_removed`.
6. **Retire and restore.** A retire calls `DELETE /crm/fields/{entity}/{key}`.
   A retired field shows a Restore control, which calls
   `POST /crm/fields/{entity}/{key}/restore`.
7. **Required.** A toggle sends `required`.
8. **Default.** The default editor is `FieldInput`. It refuses a bad value
   before the save. It shows a 422 beside the field.
9. **System fields.** For a system field, the studio offers label, hide
   and order only. It has no type menu, no retire, no required and no default. A system field
   that the gateway needs offers no hide.
10. **The type menu.** On a field that exists, it offers the matrix changes
    only.
11. **The parity fence.** `test_crm_field_type_change_parity.py` reads
    `TYPE_CHANGES` from `lib/fieldStudio.ts`. It compares it with
    `TYPE_CHANGES` in `field_studio.py`, as
    `test_crm_stage_discipline_parity.py` does for `REQUIREABLE_FIELDS`. A
    change on one side only turns it red.
12. **Who sees it.** A member never sees the `fields` section. An admin
    with the flag off sees the read-only `FieldsCard` of today. An admin of
    a Mirror org sees it too.
13. The `visual-review` skill shows the studio. Check light mode, dark mode,
    compact density, a changed accent and phone width.

**Fences.** `app/crm/components/crmC4.test.ts` (new),
`tests/unit/test_crm_field_type_change_parity.py` (new),
`app/crm/components/crmC1.test.ts` and `app/crm/components/crmC4p.test.ts`.

**Verification.**

```bash
uv run pytest tests/unit/test_crm_field_type_change_parity.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

**Built as (2026-10-14, branch `crm-c4c`).** 🔨 BUILT, not merged. No
migration, no flag and no gateway change. The re-audit gave GO, and the three
anchors above now carry the measured lines.

- **The files.** `lib/fieldStudio.ts` holds the rules and the eight studio
  calls, each through `call` of `api.ts`. `components/FieldStudio.tsx` draws
  the studio. `FieldStudioFieldDialog.tsx`, `FieldStudioOptions.tsx` and
  `FieldStudioSectionDialog.tsx` draw the forms. `FieldsCard.tsx` switches to
  the studio.
- **Who sees it.** `fieldsCardShape` gives the studio only when the layout
  says `studio_admin`. A failed read gives an error with Retry, and a first
  read gives a skeleton. Mirror mode reads no layout. Its note now ends "Edit
  fields in Zoho." (owner brief, 2026-10-14).
- **The layout on screen.** One tab for each record type. The fields in no
  section come first, then each section, then the retired fields.
  `layoutBody` numbers the fields in that order, so the order on screen is the
  order of `position`. A drop takes the place of the row under it, as the
  stage grid does. A drop on a section header puts the field first in it.
- **A system field.** The studio reads "the CRM needs it" from `required:
  true` on a system row of the layout (`field_wire`, `fields.py`). It does
  not copy a list. Its form offers the label and a hide only. A drag moves
  it, also into a section.
- **The options.** A saved option offers Retire and Restore. Only a new
  option, which has no `value` yet, offers Remove. A new option cannot be a
  default until the save gives it a `value`.
- **A refusal.** `errorPart` puts a 422 beside the control that its `code`
  names. A refusal with `CrmError.field` goes beside the default editor,
  because the default is the only value that the studio sends. A refusal of
  a drag, a restore, a retire or a section delete shows at the top of the
  card. Each write calls `refresh` of `useFieldLayout`, also after a
  refusal, and it drops the cached field definitions of the entity.
- **The parity fence** also holds `LABEL_MAX`, `OPTION_LABEL_MAX` and
  `HELP_MAX` to the Python, because the forms check them before the save.
- **The visual check.** Playwright stubbed the layout on a temporary preview
  page. It showed the studio for deals, the create form, the option editor, a
  retired field and a system field. Each was in dark, light, compact, the Rose
  accent and at 390 px. A real HTML5 drag of a field and of a section sent one
  `PUT` each. At 390 px the header note was too narrow, and the fix is in. The
  implementer deleted the page.
- **Not in this slice.** The `visual-review` skill did not run, and the
  Playwright check stood in for it.

**Review round 1 (2026-10-14).** The coordinator decided each item.

1. **A required field that no member can fill (P1).** The gateway gives 422
   `required_unfillable` for a required field that is hidden with no default.
   It gives the same 422 for a required picklist or multi-select with no
   active option. `check_fillable` in `field_studio.py` runs at a create and
   at a PATCH. So it also refuses a hide, a cleared default, a new "required"
   and a retire of the last active option. `checkDraft` refuses the same
   shapes before the save. It also refuses text in "New option" that the
   admin did not add: "Add or clear the new option." R8 case:
   `test_a_required_field_that_no_member_can_fill_gives_422`.
2. **A failed drop after a tab switch.** The tabs are off while a write runs.
   `revertedOrder` goes back to the served layout only on the tab of the drop.
3. **A close during a save.** Each dialog ignores Escape and the scrim while
   its save runs (`guardClose`). A refusal that comes after the form is gone
   shows in the notice of the studio.
4. **Move up and Move down.** Each field, section and option has the two
   buttons, so a keyboard and a phone can change the order. A move sends the
   same full order as a drag (`stepField`, `stepSection`, `moveOption`).
5. **The options of a PATCH.** The save reads the options again
   (`mergeOptions`). It applies only the changes of this dialog. Those are a
   rename and a retire by `value`, each new option, and the order. An option that another admin also
   changed gives "Someone else changed the options. Reopen to see them."
6. **A failed layout read** shows "The fields could not be read." and Retry.
   It never says "Field editing comes later."
7. **The notes.** `typeChoices` of a system field has a test. A section
   delete counts its retired fields too (`sectionFieldCount`).
   `src/components/ui/` has no shared Card, so the studio keeps the frame of
   the settings cards.

### 20.8 CRM-C5: Field studio and stage order written to Zoho (Mirror)

**Gate.** AGENT-SAFE to build, with the flag off. 🔴 **OWNER-GATE** to turn
the flag on for an org, and for the first write to a live Zoho. A write to a
customer's Zoho is a write to a third party (`CLAUDE.md` §3a rule 3). C5
needs its own spec audit before dispatch, as CRM-Z9 does.

**The flag.** `CRM_ZOHO_CONFIG_WRITE_ORGS` in `routes/crm/flags.py`, with the
grammar of `CRM_MIRROR_ORGS`. It ships empty. It is separate from the record
flag of CRM-Z9, because a field change reaches every user of that Zoho.

**The consent.** C5 extends the second consent of §19.9. The read consent
does not change, and `ZOHO_READ_SCOPES` gets no write scope. If CRM-Z9 has
not built the second consent route, C5 builds it to the rules of §19.9. The
slice that comes second adds its scopes to the same route.

C5 asks for the narrowest scopes, never `.ALL`. Each name is on a Zoho v8
page:

| Scope | Why | Source |
|---|---|---|
| `ZohoCRM.settings.fields.CREATE` | Create a custom field | [create-custom-field](https://www.zoho.com/crm/developer/docs/api/v8/create-custom-field.html) |
| `ZohoCRM.settings.fields.UPDATE` | Label, help text, default, picklist add and rename | [update-custom-fields](https://www.zoho.com/crm/developer/docs/api/v8/update-custom-fields.html) |
| `ZohoCRM.settings.layouts.UPDATE` | Sections, required, and a move to Unused | [update-custom-layout](https://www.zoho.com/crm/developer/docs/api/v8/update-custom-layout.html) |
| `ZohoCRM.settings.pipeline.UPDATE` | Stage order in a pipeline | [update-pipeline](https://www.zoho.com/crm/developer/docs/api/v8/update-pipeline.html) |

C5 never asks for `ZohoCRM.settings.fields.DELETE`. A retire in Metorite
moves the field to Unused in Zoho. It never deletes a Zoho field or its data.

**What Zoho allows, and what C5 offers.** Paths are under `/crm/v8`.

| Edit | Zoho API | C5 offers it |
|---|---|---|
| Create a custom field | `POST /settings/fields?module=`, 5 fields at most for each call | Yes |
| Rename, help text, default value | `PATCH /settings/fields/{id}?module=` | Yes |
| Add or rename a picklist option | `PATCH` with `pick_list_values`, by `id` or `actual_value` | Yes |
| Retire an option, hide a field | `PATCH /settings/layouts/{id}?module=` with `_delete: {permanent: false}` | Yes |
| Add a section, set required | `PATCH /settings/layouts/{id}?module=` | Yes |
| Stage order in a pipeline | `PUT /settings/pipeline/{id}?layout_id=` with `maps[].sequence_number` | Yes |
| Change a type | Zoho refuses it | No |
| Change an API name | Zoho allows it in its own UI only | No |
| Order fields or sections | No documented write. **UNVERIFIED** | No. The UI says "Order in Zoho" |
| Order picklist options and Lead Status | `sequence_number` shows in reads only. **UNVERIFIED** | No. The C3 overlay holds it |
| Stage probability and forecast type | No documented write. **UNVERIFIED** | No. The C3 overlay holds it |
| Lead conversion mapping | `convert_mapping` is read only. **UNVERIFIED** | No |

Before the build, test each "Yes" row against a Zoho sandbox org. A row that
fails moves to "No". The sandbox is the owner's to set up (§12).

**Scope.**

1. **The writer.** New `crm_sources/zoho/config_writer.py`, inside the
   source seam. It is the one code path that writes Zoho metadata. It
   refuses an edit when the stored scopes lack the scope of that edit
   (§19.9 rule 6).
2. **The routes.** The C4 studio routes and the C3 order route
   (`PUT /crm/statuses/{kind}/order`) check the
   mode. In Mirror mode with the flag on, they call the writer and write
   nothing to Postgres. In Mirror mode with the flag off, they give 409.
3. **Zoho first, then the mirror.** After a 2xx from Zoho, the route reads
   `GET /settings/fields?module=` for that one module, at 1 credit. It
   writes the result through the sync's field path, and returns the new
   definitions.
4. **Errors.** A Zoho error gives 502 with the Zoho `code` and `message`,
   and writes no local row. The studio shows the message beside the field.
   `LIMIT_EXCEEDED` shows "Zoho allows N custom fields in this module on
   your edition."
5. **The limit.** N comes from the edition in the source profile: Standard
   10, Professional 155, Enterprise 300, Ultimate 500, for each module. An
   unknown edition shows the Zoho message only.
6. **Without the flag.** The Mirror studio is read only. Each field shows
   "Edit in Zoho", a link from `deep_link` and the org domain (CRM-Q1).
7. **The audit and the budget.** Each Zoho write writes one audit line: the
   admin, the module, the edit and the Zoho code. It holds no record value
   and no token. Each write counts against the sync budget of the org.

**Non-goals.** Record write-back (CRM-Z9). A path through Zoho's MCP (§7.2).
The `ingestion` writer stays for records only. Custom modules in Zoho.

**Files.** `crm_sources/zoho/config_writer.py` (new), and
`routes/crm/connection.py` if CRM-Z9 has not built the consent. Also
`flags.py`, `field_studio.py`, `admin.py`, `crm_sync/engine.py` (a field
read of one module), the Fields and Deal stages sections, and the fences.

**Done when.**

1. A fake-Zoho test sends a create, a rename and a stage reorder. Each is
   one request with the body of the table. A 400 `LIMIT_EXCEEDED` gives
   502 and writes no row.
2. The same test sends no request with the flag off, or for a connection
   that lacks the scope.
3. An R8 test shows that the field read writes the new definition, and
   that org B does not change.
4. A test shows that `ZOHO_READ_SCOPES` holds no `CREATE`, `UPDATE` or
   `DELETE` scope.
5. `crmC5.test.ts` shows "Edit in Zoho" with the flag off, and the error
   line under a field.
6. **Owner act, not the build.** The owner turns the flag on for a test
   Zoho org and makes one write. The evidence is the field in Zoho and the
   audit line.

**Fences.** `tests/unit/test_crm_zoho_config_write.py` (new),
`tests/unit/test_crm_zoho_config_write_r8.py` (new, R8, `_DB_GATE`),
`tests/unit/test_crm_upsert_from_source_fence.py` and
`app/crm/components/crmC5.test.ts` (new).

**Verification.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_crm_zoho_config_write.py tests/unit/test_crm_zoho_config_write_r8.py tests/unit/test_crm_upsert_from_source_fence.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

### 20.9 CRM-C6: Field mapping across modules

**Gate.** AGENT-SAFE. The Native write sits behind `CRM_FIELD_STUDIO_ORGS`.

**One section, three cards.** The "Field mapping" section of CRM-C1 holds
them in this order.

**(a) Lead conversion.** Which lead field fills which Contact, Company and
Deal field.

1. **A new migration (expand only).** Take the next free number at build,
   because WS-58 MD-2d took 259 (§20.2). `crm_field_defs` gets `convert_mapping
   JSONB NULL`. A lead row holds `{"contact", "company", "deal"}`, each a
   target key or NULL.
2. **Mirror.** Zoho returns `convert_mapping` on each Leads field of `GET
   /settings/fields?module=Leads`. Its form is `{"Contacts", "Accounts",
   "Deals"}`, each a Zoho API name
   ([field-meta](https://www.zoho.com/crm/developer/docs/api/v8/field-meta.html)).
   The sync stores it with our keys. The card shows it read only, with "Edit
   in Zoho". No write API is documented (**UNVERIFIED**).
3. **Native.** An admin picks a target for each custom lead field. The
   default target has the same key and a compatible type. A pair is
   compatible when the types are equal, or when C4 item 9 (the type change
   matrix) allows the change.
4. **The convert route.** `POST /crm/leads/{id}/convert` copies each mapped
   custom value onto the new contact, company and deal, in the same
   transaction. An unmapped value stays on the lead. The fixed columns keep
   their mapping in code, and the card shows them read only.

**(b) The Field map.** The CRM-Q7a card moves into this section with no
change. Its "Suggest mappings" button is CRM-Q7b, which keeps its contract
(§18.7). Q7b calls `acompletion_with_fallback` with `feature="crm.field_map"`,
so the Router meters it (§20.1 fact 2).

**(c) Lookups.** A read-only table of each lookup field and its target, for
each entity and mirrored module. In Mirror mode the sync fills
`lookup_target` from the Zoho `lookup.module`. In Native mode the C4 studio
sets it. A target that the org does not have shows "Not mirrored".

**Non-goals.** A map between two generic modules. A Zoho write of the
conversion mapping. Activities on a convert.

**Files.** `infra/postgres/<next free>_crm_convert_mapping.sql` (new),
`routes/crm/field_studio.py`, `pipeline.py`, `crm_sources/zoho/mapping.py`,
`crm_sync/engine.py`, the Field mapping section in `app/crm/components/`, and
the fences below.

**Done when.**

1. An R8 test maps two custom lead fields in a Native org and converts a
   lead. The contact and the deal hold the two values. An unmapped value
   stays on the lead. Org B does not change.
2. The same test refuses a map between two incompatible types with 422.
3. A sync test stores `convert_mapping` and `lookup_target` from a Zoho
   fixture. A Mirror write of either gives 409.
4. `crmC6.test.ts` shows the three cards, and the read-only Mirror state.

**Fences.** `tests/unit/test_crm_convert_mapping_r8.py` (new, R8,
`_DB_GATE`), `tests/unit/test_crm_discovery.py`,
`tests/unit/test_crm_field_rules_r8.py` and `app/crm/components/crmC6.test.ts`
(new).

**Verification.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_crm_convert_mapping_r8.py tests/unit/test_crm_discovery.py tests/unit/test_crm_field_rules_r8.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

#### CRM-C6a: the Native lead-conversion mapping

**The audit (2026-10-14).** GO-NARROWED. C6a is card (a) in Native mode only.
The coordinator resolved the five blockers of the audit, and this contract
records each resolution.

**Scope.**

- A new migration at the next free number. It adds the tenant table
  `crm_convert_mappings`. The table replaces the `convert_mapping` column of
  item 1 of card (a).
- `GET` and `PUT /crm/conversion-mapping`.
- The mapping in `POST /crm/leads/{id}/convert` (`pipeline.py:614`).
- A table for each target entity in the `field-mapping` section, Native mode.

**The table.** One row holds `organization_id`, `source_key`,
`target_entity`, `target_key` (or NULL) and `skip`. `source_key` is the key of a
custom lead field. `target_entity` is `contact`, `company` or `deal`. The row is
unique for each `(organization_id, source_key, target_entity)`. The table has
FORCE RLS and one policy with USING and WITH CHECK, and the migration only
expands (R6).

**What a row means (blocker 2).**

1. A row with `target_key` NULL and `skip` false means "auto". No row at all
   also means "auto".
2. "Auto" maps to the target field with the same key, when that field is live
   and its type is compatible. With no such field, the value is not copied.
3. `skip` true means "unmapped". The conversion does not copy that lead
   field. A skip row has no `target_key`.
4. A row with a `target_key` is "explicit". The key names a custom field of
   the target entity.
5. A pair is compatible when the types are equal. It is also compatible when
   C4 item 9, the type change matrix, allows the change. A lookup pairs only
   with a lookup that has the same target entity.
6. A target field takes one lead field at most. `PUT` refuses two explicit rows
   on one target. An explicit row wins over "auto" for its target.
7. A lead field that is retired, or that is a system field, is not in the map.

**The routes (blocker 5).** Each route is for an admin only (403). The flag
`CRM_FIELD_STUDIO_ORGS` must allow the org, else 404. In Mirror mode each route
gives 409, because `crm_convert_mappings` joins `core.MIRROR_SETTINGS_TABLES`.

- `GET /crm/conversion-mapping` lists each live custom lead field. For each
  target entity it gives the effective target, the reason (`auto`, `skip` or
  `explicit`) and the compatible target fields.
- `PUT /crm/conversion-mapping` writes the whole map in one transaction. It
  checks each pair with the type rule of item 5. A target that does not exist
  gives 422, and so does a retired target. An incompatible pair gives 422. A
  refused body changes no row.

**The conversion (blockers 3 and 4).**

1. The convert route applies the map only when the flag allows the org. Else
   it converts as before.
2. A new contact, company or deal gets each mapped value.
3. A mapped value wins over the default of the target field. The default
   applies only when the mapped value is empty.
4. The convert route reuses a contact that it matches by email
   (`pipeline.py:666-679`). It reuses a company that it matches by name
   (`:701-718`). It also reuses a record that the caller names. On such a
   record, the mapping fills only the empty values. It never replaces a value
   that the record holds.
5. A select or multi-select value that is not an active option of the target
   is skipped for that field.
6. A retired target field is skipped. A hidden target field is still filled.
7. A lead with no company makes no company, as before. Then the company
   mapping does nothing.
8. The conversion is a system writer. It skips "required" and fills the
   defaults, as `_with_defaults` of C4a does.
9. The response lists each skipped value in `skipped`, with the entity, the
   two keys and the reason.
10. D95 holds. In Mirror mode the convert route gives 409, as before, and the
    mapping adds no write path.

**The section (blocker 5).**

- In Native mode the `field-mapping` section shows to an admin only when the
  layout says `studio_admin`. `settingsSections.ts:47` gets that rule.
- The CRM-Q7a Field map card stays Mirror only (`PipelineSettings.tsx:301`).
- The section holds one table for each target entity: lead field, then target
  field. Each row is a `SelectButton` with Auto, Skip and the compatible
  fields. The section uses the shared primitives only, and it navigates with
  `pushView` and `replaceView` only.

**Files.** `infra/postgres/<next free>_crm_convert_mapping.sql` (new), the
four generated tenancy files, `routes/crm/convert_mapping.py` (new),
`pipeline.py`, `core.py`, `settings.py`, `lib/settingsSections.ts`,
`lib/convertMapping.ts` (new), `components/ConvertMappingCard.tsx` (new),
`PipelineSettings.tsx`, `page.tsx` and the fences below. C6a does not touch
`field_rules.py`, `mapping.py` or `FieldMapCard.tsx`, because CRM-C6c edits
them.

**Done when.**

1. An R8 test maps two custom lead fields in a Native org and converts a
   lead. The contact and the deal hold the two values. A skipped value is not
   copied. Org B does not change.
2. `PUT` refuses an incompatible pair, a target that does not exist and a
   retired target, each with 422. The stored map does not change.
3. "Auto" copies a lead field to a target field with the same key and a
   compatible type. A NULL row and no row give the same result.
4. A matched contact keeps each value that it holds, and gets each value
   that it lacks.
5. A mapped value wins over a default. An inactive option is in `skipped`
   with its reason. A hidden target is filled. A retired target is skipped.
6. Each route gives 403 for a member and 409 in Mirror mode. It gives 404
   for an org that the flag does not allow.
7. A static fence reads the migration. It requires ENABLE, FORCE and one
   policy with USING and WITH CHECK.
8. `crmC1.test.ts` shows `field-mapping` to a Native admin with
   `studio_admin`, and hides it in each other Native case. `crmC6a.test.ts`
   shows the rows and the choices of the table.

**Fences.** `tests/unit/test_crm_convert_mapping_r8.py` (new, R8,
`_DB_GATE`), `tests/unit/test_crm_convert_mapping.py` (new: the rules with no
database, and the RLS fence), `test_crm_field_studio_r8.py`,
`test_crm_mirror_readonly.py`, `test_tenant_coverage.py`, `crmC1.test.ts` and
`crmC6a.test.ts` (new).

**Verification.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_crm_convert_mapping_r8.py tests/unit/test_crm_convert_mapping.py tests/unit/test_crm_field_studio_r8.py tests/unit/test_crm_mirror_readonly.py tests/unit/test_tenant_coverage.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

**CRM-C6b (not in C6a).** Mirror mode: the sync stores the Zoho
`convert_mapping`, and the card shows it read only. C6b also holds the lookup
targets of Mirror mode and the `module:<ApiName>` words. C6b waits for a real
Zoho read of a Leads field.

**Built as (2026-10-14, branch `crm-c6a`).** 🔨 BUILT, not merged. Migration
261 holds `crm_convert_mappings`. The slice adds no flag: the routes and the
conversion read `CRM_FIELD_STUDIO_ORGS`, which ships empty.

- **The routes.** `routes/crm/convert_mapping.py`. `GET` gives `fields` and
  `targets`. `fields` lists each live custom lead field in layout order. Each
  field has a cell for each entity with `target_key`, `reason`, `problem` and
  `choices`. `targets` lists the custom fields of each entity, also the
  retired ones, so the screen can name a retired explicit target.
- **The PUT body.** `{"rows": [...]}`. The route stores each row as the body
  sends it, also a row that means "auto". The screen sends no row for "auto".
- **The 422 codes.** `mapping_source`, `mapping_twice`, `mapping_skip_target`,
  `mapping_target`, `mapping_target_retired`, `mapping_type` and
  `mapping_target_twice`. A unique violation gives 409 `mapping_changed`.
- **Four details that the contract left open.** The builder decided them.
  1. A retired explicit target, or one of a changed type, stays in the map.
     The read names it in `problem`, and the conversion skips it.
  2. The conversion skips a multi-select value whole when one of its options
     is not active. It does not cut the list.
  3. The conversion reuses a record that the caller names in the convert
     body, as it reuses a matched record. The map fills only its empty values.
  4. `skipped` also gives `record_has_value` for a value that a reused record
     keeps, and `invalid_value` for a value that the target check refuses.
- **In Mirror mode** each route gives 409 `mirror_mode_settings` with "The
  conversion mapping comes from Zoho. Change it in Zoho." The conversion
  reads no map in Mirror mode.
- **The screen.** `ConvertMappingCard.tsx` reads the map through
  `useCachedResource`, so a change in the Fields section wakes it. A choice
  sends the whole map and reads it again. A refusal shows at the top of the
  card.
- **Not in this slice.** C6b.

**Review round 1 (2026-10-14).** The verifier and the reviewer found one P1.
The coordinator decided each item.

1. **A broken row never blocks a save (P1).** The screen sends the whole map.
   `check_rows` now passes an explicit row that equals its stored row, also
   when its target retired or changed type. It checks only a new or a changed
   row. A new row on a retired target gives 422 with "<target> is retired.
   Set this cell to Auto or Skip, or restore the field." The cell shows its
   problem and a "Set to Auto" button.
2. **Two writes at once (P2).** The `PUT` takes `pg_advisory_xact_lock` on a
   key of the org before it reads and writes. Migration 261 adds the partial
   unique index `crm_convert_mappings_one_target` on `(organization_id,
   target_entity, target_key)` for each explicit row. 261 is not deployed, so
   the file changed in place, and it stays idempotent.
3. **The fill of a reused record (P2).** `fill_existing` reads `custom` again
   `FOR UPDATE` before it fills. A value that lands after the match stays.
4. **A blocked auto copy.** An explicit row with a `type_mismatch` target
   still claims it. The same-key auto cell that it blocks now has the problem
   `type_mismatch`, and the conversion lists the value in `skipped`.
5. **The note after a convert.** The page shows a toast "N fields were not
   copied", with each field, its entity and its reason.

The new R8 fences cover the broken row, two `PUT` writes at once and the
index. They also cover the 409 path, the stale fill, the blocked auto copy
and a conversion in the second org. The hermetic suite holds the unchanged row and
the index. The vitest file holds the broken cell and the note. A mutation
proved each fence.

### 20.10 CRM-C7: AI reach

**Gate.** AGENT-SAFE. Each new tool reads only. Each read goes through a
`/crm` route as the member, so the access rule and the tenant apply (§10.8).
No agent gets SQL. `acb_skills/history_tools.py` records that rule.

**Scope.**

1. **One implementation of the read tools.** New
   `packages/acb_skills/acb_skills/crm_tools.py`. `crm-assistant` imports its
   read tools from there, and `agent-crm` already depends on `acb-skills`.

   | Tool | Route | Notes |
   |---|---|---|
   | `crm_list_records` | `GET /crm/{entity}` | Status, owner, pipeline, date ranges and `custom.<key>` (CRM-Q8). `page_size` up to 50 |
   | `crm_get_record` | `GET /crm/{entity}/{id}` and `/crm/fields/{entity}` | Labels for each custom key and option value |
   | `crm_list_modules`, `crm_list_module_records`, `crm_get_module_record` | `GET /crm/modules...` (CRM-Q6b) | Native gets an empty list |
   | `crm_report` | `GET /crm/reports/{kind}` | `pipeline`, `funnel`, `win-loss` or `owners` |
   | `crm_list_fields` | `GET /crm/fields/{entity}` | Labels, types and options |
   | `crm_list_pipelines` | `GET /crm/pipelines` | With the effective stage probability (CRM-C3) |
   | `crm_deal_contacts` | `GET /crm/deals/{id}/contacts` | With the roles |
   | `crm_list_owners` | `GET /crm/owners` | |
   | `crm_aggregate` | `GET /crm/aggregate` (new) | Item 2 |
   | `crm_stage_dwell` | `GET /crm/aggregate/stage-dwell` (new) | Item 2 |

2. **One row cap.** A list tool takes `page` and `page_size`, and
   `page_size` is 500 at most (CAPS-4, task 5431, raised it from 50). The
   tool reads route pages of 100, the route cap. A tool answer holds 500
   rows and `TOOL_RESULT_SPILL_CHARS` (24,000) characters at most. A cut
   answer ends with one CUT line, which names the rows shown and the file
   path for every row. Only a tool with `page_size` takes the 24,000
   bound. A tool with no `page_size` keeps its whole answer. A list that a
   tool pages itself keeps pages of 50 (`LIST_PAGE`). The route pages by
   offset, with no snapshot and no cursor. So a write between two route
   reads can move a page edge by one row. Each route read runs its own
   count. `READ_BUDGET` counts tool calls and not route reads, so a run
   makes at most 200 x 6 = 1,200 route reads. When
   more rows exist, it ends with "More: page=N". `search_crm` and
   `get_pipeline` take the same cap of 50, in place of 25.
3. **The aggregate routes.** New `routes/crm/aggregate.py`. Any member that
   the access rule admits may call them.
   - `GET /crm/aggregate` takes `entity`, `measure` and `group_by`, plus
     each CRM-Q8 filter. `measure` is `count`, `sum_amount` or `weighted`.
     `group_by` is `status`, `owner`, `pipeline`, `source`, or a `month` of
     `created`, `updated` or `close`. Any other value gives 422. The SQL is
     fixed text with bound values. `weighted` uses the C3 effective value.
     If C3 has not merged, C7 reads `probability`, and C3 changes it.
   - The filters come from the one Q8 builder: `ExtraFilterInput` and
     `extra_filters` (`routes/crm/core.py:982` and `:994`). `aggregate.py`
     holds no second copy of the filter SQL.
   - `GET /crm/aggregate/stage-dwell` reads `crm_status_changes`. It gives
     the median and 90th percentile days in each stage. It lists the open
     deals past `max_dwell_days`, or past a `days` argument. It is the read
     half of CRM-I1, which still owns the UI.
   - **Mirror mode has no stage history.** The sync writes no row to
     `crm_status_changes`. So in Mirror mode `stage-dwell` returns an empty
     result with `reason: "mirror_no_history"`. The tool then says "Zoho
     does not send the stage history, so the CRM cannot measure time in a
     stage."
   - `routes/crm/__init__.py` imports `aggregate`, as it imports the other
     route modules.
4. **The mode, for a member.** New `GET /crm/mode` returns `{mode}` to any
   member that the access rule admits. `GET /crm/settings` stays admin only.
5. **No record-write tool in Mirror mode.** At run assembly, after
   `_apply_own_tool_scope` (`orchestrator/executor.py:1189` and its two
   siblings), a filter reads `GET /crm/mode` as the member. In Mirror mode
   it drops `create_lead`, `update_deal_status` and `convert_lead`.
   `log_activity` stays, because a Metorite-only note saves in Mirror mode
   (CRM-Z6). If the read fails, the tools stay, and the 409 relay of today
   is the fallback.
6. **Every agent can reach the CRM (owner decision, 2026-10-12).** The owner
   asked that the data is open to any agent.
   - A new family `crm` in `skill_families.py` holds the read tools.
     `_tool_injection.py` injects it as it injects `query_history`.
   - `crm` joins `DEFAULT_PROFILE` (`skill_families.py:228`). An agent with
     no `tool_scope` gets the CRM read tools, as it gets each other
     injectable tool. The orchestrator's `config.json` scope names them.
   - The gateway stays the only gate: the kill switch `CRM_ENABLED`,
     `feature:crm`, and the access rule.
   - The tool message tells the two refusals apart. A 404 says "The CRM is
     off for this organization." A 403 says "The CRM is not open to you."
   - `acb_skills/addendum.py` gets the family text, as each family has.
7. **Remove `agent-sales-assistant`.** The owner said on 2026-10-12 that it
   does not exist and is not needed. Remove each reference, and do not
   point it at another agent.
   **Item 7 exception (decision, 2026-10-13): email drafting consults
   `crm-assistant` with the member's identity.** The consult sends
   `user_email`, so the CRM tools read as that member, and a draft gets
   real CRM context. The meeting copilot gets no CRM row: its
   `call_agent` carries no member, and a CRM tool refuses such a run.
   - `apps/services/gateway/agents.json`, the registry entry. The same PR
     deletes it. `_load_dynamic_agents` copies each `agents.json` entry into
     the database on each call (`routes/agent.py:786`). So a kept entry
     brings the row back after migration 256.
   - **Migration 256** runs `DELETE FROM dynamic_agents WHERE name =
     'agent-sales-assistant'`. No foreign key points to that table.
   - `gateway/routes/agent.py:596` (a comment) and `:1135` (the `@sales`
     example).
   - `orchestrator/agents.py:67`, `:271` and `:279`. #981 deleted the
     orchestrator's `instructions.md` on 2026-10-14.
   - `gateway/routes/notes/copilot_context.py:57` and `:261`.
   - `gateway/routes/email/automation/drafting.py:1191`, `:1202` and `:1231`.
   - `src/components/AgentChat.tsx:146`, `src/app/api/agent/chat/route.ts:764`
     and `src/app/email/lib/useDraftSession.ts:63`.
   - `tests/unit/test_agent_config_runtime.py:95` and the `_AT_BUILD` entry
     at `:110`. Both held the label for WS43-G11. The removal ends that wait.
   - Seven unit tests, `assistantCheckpoint.test.ts`, `e2e/chat.spec.ts` and
     two scripts use the name as a sample. Give each another live agent
     name. `grep -rlE "sales[-_]assistant"` lists them.
   - The docs that hold WS43-G11 open get one line each, which says that
     the agent is gone and the item is moot: `work_plan.md:5399`, and
     `specs/maf_coding_engine.md:1633`, `:4318` and `:5451`.
   - Migrations 15 and 16 name it in two comments. They are history and do
     not change.
8. **WS-55 stays out.** The inbound MCP server excludes the CRM in v1.
9. **The AI cost.** A read tool calls no model. The agent's own model calls
   already go through the Router. CRM-I3 and CRM-I4 still wait for UX-Q3.

**Non-goals.** A new sales agent. The owner configures one later. A new
write tool.

**Files.**

- New: `packages/acb_skills/acb_skills/crm_tools.py`,
  `routes/crm/aggregate.py`, `infra/postgres/256_remove_sales_assistant.sql`,
  and the new tests below.
- Skills: `acb_skills/skill_families.py` (the family and `DEFAULT_PROFILE`)
  and `acb_skills/addendum.py`.
- Orchestrator: `orchestrator/_tool_injection.py`, `orchestrator/executor.py`
  and `apps/agents/agent-orchestrator/config.json`.
- Agent: `apps/agents/agent-crm/agents.py`, `config.json` (`own_tool_scope`)
  and `instructions.md`.
- Gateway: `routes/crm/__init__.py` (the router import) and
  `routes/crm/settings.py` (`GET /crm/mode`).
- The files of item 7.

**Done when.**

1. `test_crm_agent.py` shows each new tool calling its route with the member
   headers. The answer shows labels, not raw keys.
2. `test_crm_agent.py` shows that a list tool sends `page_size` 50 at most.
   It shows that an answer of 60 rows holds 50 and ends with "More: page=2".
3. `test_crm_agent.py` shows the 404 message and the 403 message apart.
4. An R8 test shows each measure and group, and a 422 for an unknown value.
   It shows the effective probability and the dwell numbers. A second org
   sees no row. A Mirror org gets an empty dwell result with its reason.
5. A test in `test_crm_aggregate.py` proves that `aggregate.py` calls
   `extra_filters`. It holds no custom-field filter SQL of its own.
6. An R8 test calls `GET /crm/mode` as two members. The member that the
   access rule admits gets the mode. The other member gets 403.
   `GET /crm/settings` still gives 403 to that member.
7. `tests/unit/test_crm_agent_mode_filter.py` shows that a Mirror member's
   run lacks the three record-write tools and keeps `log_activity`. A
   failed mode read keeps all four.
8. `test_skills_registry.py` passes with the `crm` family. A test shows an
   agent with no `tool_scope` gets the CRM read tools.
9. The new `test_no_sales_assistant.py` scans the tree with the pattern
   `\b(agent[-_])?sales[-_]assistant\b`. That matches
   `agent-sales-assistant`, `agent_sales_assistant`, `sales-assistant` and
   `sales_assistant`. It fails on a match outside `project-docs/`, `docs/`,
   `infra/postgres/` and the fence itself.
10. An R8 test applies migration 256, then calls `_load_dynamic_agents`. The
    row of `agent-sales-assistant` does not come back.
11. After the deploy, the ledger shows 256. A count of the row in
    `dynamic_agents` gives 0.

**Fences.** `tests/unit/test_crm_agent.py`, `tests/unit/test_crm_aggregate.py`
(new), `tests/unit/test_crm_aggregate_r8.py` (new, R8, `_DB_GATE`),
`tests/unit/test_crm_agent_mode_filter.py` (new),
`tests/unit/test_skills_registry.py`, `tests/unit/test_no_sales_assistant.py`
(new), `tests/unit/test_remove_sales_assistant_r8.py` (new, R8, `_DB_GATE`)
and `tests/unit/test_agent_config_runtime.py`.

**Verification.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_crm_agent.py tests/unit/test_crm_agent_write.py tests/unit/test_crm_aggregate.py tests/unit/test_crm_aggregate_r8.py tests/unit/test_crm_agent_mode_filter.py tests/unit/test_no_sales_assistant.py tests/unit/test_remove_sales_assistant_r8.py tests/unit/test_agent_config_runtime.py -q
uv run pytest tests/unit/test_copilot_resume.py tests/unit/test_delegation_no_egress.py tests/unit/test_h201_readers_under_rls.py tests/unit/test_memory_authorization.py tests/unit/test_notes_copilot_context.py tests/unit/test_resolve_agent_for_run.py tests/unit/test_rooms.py -q
uv run pytest tests/unit/test_skills_registry.py tests/unit/test_generated_addendum.py tests/unit/test_skill_index.py tests/unit/test_skill_toggle_enforcement.py tests/unit/test_integrations_skills_route.py tests/unit/test_crm_kill_switch.py tests/unit/test_crm_access.py -q
uv run ruff check packages/acb_skills/acb_skills/crm_tools.py packages/acb_skills/acb_skills/skill_families.py packages/acb_skills/acb_skills/addendum.py apps/services/gateway/gateway/routes/crm/aggregate.py apps/services/gateway/gateway/routes/crm/settings.py apps/services/orchestrator/orchestrator/_tool_injection.py apps/agents/agent-crm/agents.py
uv run mypy packages/acb_skills/acb_skills/crm_tools.py apps/services/gateway/gateway/routes/crm/aggregate.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/assistantCheckpoint.test.ts
```

**Built as (2026-10-13, branch `crm-c7`).** 🔨 BUILT, not merged. The
build follows the resolutions D1 to D11 of the dispatch.

- **The tools.** `packages/acb_skills/acb_skills/crm_tools.py` holds the 12
  read tools. An answer holds 50 rows at most, and `page_size` goes up to 50
  (D1). CAPS-4 (task 5431) later raised `page_size` to 500 (item 2 above). `search_crm` caps at 50. A 404 from the kill switch and a 403 from
  the access rule each come back as a sentence (D3). A missing record is
  still an error.
- **The family.** `crm` is `scope_governed` and in `DEFAULT_PROFILE` (D2).
  The `tool_scope` of the orchestrator and the `own_tool_scope` of
  `crm-assistant` name the 12 tools. `tool_annotations.TOOL_ANNOTATIONS`
  holds their risk, and the risk block does not list them.
- **The routes.** `routes/crm/aggregate.py`. The month groups are
  `created_month`, `updated_month` and `close_month`. In Mirror mode
  `created_month` is a 422, as the Q8 created filter is. The aggregate builds
  its filters through `records.list_query`, the one list builder (D10).
  Weighted reuses `core.WEIGHTED_SQL`, one lane at a time. Stage dwell takes
  `days`, `page` and `page_size`. In Mirror mode it gives an empty result
  with a `reason` (D9). `GET /crm/mode` is in `settings.py`.
- **The Mirror filter.** `_tool_injection._drop_mirror_record_writes` runs
  after `_apply_own_tool_scope` at the three sites. A `no_egress` run reads
  nothing, because the egress control drops the three writes there anyway.
- **The removal.** The migration is **256**, not 254. The open PR #938 holds
  254, and the CRM-C3 worktree holds 255. ⚠️ `dynamic_agents` has FORCE row
  level security in production (`generated/04_policies.sql`). So the
  migration binds each tenant in turn, as 221 does. The email draft
  consult names `crm-assistant` (the item 7 exception). The meeting
  copilot has no CRM row. WS43-G11 is moot.
- **Review round 1.** A tool refuses an identity with no `@` (a shared
  room's compartment), and it sends nothing. The export also builds its
  filters through `records.list_query`. The refusal test covers each of
  the 12 tools.
- **The fences.** `test_crm_aggregate_r8.py`, `test_crm_aggregate.py`,
  `test_crm_agent.py`, `test_crm_mirror_run_tools.py`,
  `test_skills_registry.py`, `test_no_sales_assistant.py`,
  `test_no_sales_assistant_r8.py` and `test_agent_config_runtime.py`.
- **Open.** Done-when 6 waits for the deploy: the ledger shows 256, and a
  count of the row in `dynamic_agents` gives 0.

### 20.11 What the CRM still lacks against Zoho

This list reads §6, §9, §13.7, §18.5, §19.2 and §19.3. It names what stays
unbuilt after CRM-C1 to CRM-C7. It writes no contract.

**Planned in this spec, not built.**

- **Daily work.** Activities view (CRM-X5), follow-ups in the task store
  (CRM-S1), notifications (CRM-S11) and the onboarding list (CRM-X13).
- **Pipeline.** Pipeline health and idle days (CRM-I1), and targets with
  the forecast by month (CRM-I2). Win moments (CRM-X6 and CRM-X7), a board
  you can shape (CRM-X8) and win likelihood (CRM-X14).
- **Data.** CSV import (CRM-S3), bulk edit (CRM-S4), and duplicate check and
  merge (CRM-S5 and CRM-I6). Web forms (CRM-S8), field history (CRM-S10),
  multi-currency (CRM-S12 and CRM-Q11), and tags (CRM-Q13).
- **Zoho.** Record write-back (CRM-Z9), near-real-time sync (CRM-Z8),
  per-owner visibility (CRM-Q12), and the Zoho layout on the record page
  (CRM-Q10). C4 builds the Native half of CRM-Q10.
- **Process.** Stage transition forms and cadences (§19.3). A cadence waits
  for UX-Q4.
- **AI.** Deal brief and weekly digest (CRM-I3 and CRM-I4). They wait for
  UX-Q3.

**Not in this spec at all (new).**

| Gap | What Zoho has |
|---|---|
| Validation rules | A rule on a field value that blocks a save |
| Assignment rules | Round robin, or a rule by source or region, for a new lead or deal |
| Workflow rules | On a create, an edit or a date: update a field, make a task, send a mail or call a webhook |
| Blueprints | A required process for each stage, with checks at each move |
| Email templates and mass email | Templates with merge fields, and a send to a list |
| Approval processes | A record waits for an approver before it moves |
| Territories | Records grouped by region, with their own access |
| Lead scoring | Points from fields and activity. CRM-X14 scores deals only |
| Field permissions for each role | Who sees and edits each field |
| A recycle bin | A deleted record comes back within a time limit |

**Recommended order after CRM-C1 to CRM-C7.**

1. **CRM-I1.** C3 and C7 already build its two halves.
2. **CRM-S1, then CRM-X5.** Follow-ups in the task store, then the view.
3. **CRM-I2.** The owner answered UX-Q2.
4. **CRM-Z9**, flag off. The owner answered UX-Q6.
5. **Validation rules (new).** Small, and the C4 layout is their home.
6. **CRM-S3, then CRM-S5.** Import, then duplicate check and merge.
7. **CRM-S4**, with CRM-X9 first.
8. **Assignment rules (new).** They need the owner list of CRM-X1 only.
9. **CRM-X8, then CRM-X6 and CRM-X7.**
10. **Workflow rules and email templates (new).** A field update and a task
    need no owner answer. A mail action waits for UX-Q4.
11. **CRM-S8** web forms.
12. **CRM-Q11, CRM-Q12 and CRM-Q13.**
13. **Blueprints, approvals, territories and lead scoring (new).** Last,
    because they matter most to large sales teams.

### 20.12 CRM-U8: the two-row toolbar and saved views

*(2026-10-20, owner: the filters are "a little too overloaded". Built.)*

Every list and board has two rows under the app bar. The old stage pills, the second filter row and the Columns band are gone.
The app bar keeps Refresh and New only.

- **Row 1, which view.** Chips: "All deals" (the default), the private views, then the shared views. At the right end: the pipeline, the List and Board switch, Board options, Columns and Export.
- **Row 2, what is filtered.** Search, Stage (Status on leads), Owner, one chip for each filter in force, "+ Filter", Clear, and the count. The board has no search, no Stage and no count.
- **"+ Filter".** One panel lists every field in groups (Dates, Picklists, Numbers, Text, Other). A picklist shows how full it is, and the fullest comes first. A chip reopens its editor.
- **The dirty rule.** One rule serves every list (`dirtyState`). The default view with a filter, a sort or columns set shows "+ Save view". A saved view that differs shows "Update view" and "Reset". "Update view" needs edit rights.
- **The chip menu.** A right click, or the "View options" button, opens Rename, Share or Make private (admin) and Delete. The rail no longer nests views.
- **Columns.** A saved view keeps its columns on the view. The default view keeps them in the browser.
- **Module lists.** A generic module list has the same two rows. Its scope key is `module:<api_name>`. Migration 287 widens the `crm_views` check, and `views.py` accepts the key. CRM-U9 gave it the field filters (below). It has no Export.
- **Phone.** Row 1 scrolls. Row 2 is Search and one "Filters (n)" button that opens a sheet.
- **The shared seam.** `src/lib/savedViews/` holds the model, `orderViews`, `dirtyState` and the hook. `src/components/ViewChips.tsx` draws row 1. Projects (`pm_views`) is the next user.

**Fences (R7).** `src/lib/savedViews/index.test.ts` holds the order, the dirty rule and the chip list. `crmU8.test.ts` holds the field groups, the fill order, the filter chips, the module key and the app bar. `tests/unit/test_crm_views_entity.py` holds the server key and the migration check. `crmQ8.test.ts` holds the rail without nested views.

#### Module field filters (CRM-U9)

*(2026-10-20. Built.)* A generic module list has the "+ Filter" panel, the chips, Clear and the Owner picker of the four core lists.

- **Gateway.** `GET /crm/modules/{module}/records` takes `owner` (`me` is the caller), `updated_from`, `updated_to` and `custom.<key>=<value>` or `custom.<key>.in=a,b`. The values match the `fields` JSONB by equality, or by one item of a stored array.
- **One seam.** `core.custom_value_clauses` builds the SQL for the core lists and the module lists. Every key and value is a bound parameter.
- **Unknown keys.** A custom key with no definition is ignored. A bad day is a 422. A module record keeps no created date, so only the Updated range exists.
- **Definitions.** The list response already carries `field_defs`. No new endpoint was needed. The bar offers the picklist, checkbox, number and date fields.
- **URL and views.** The URL carries `cf.<key>` on a module tab. A saved module view holds `filters` as the core views do.

**Fences (R7).** `tests/unit/test_crm_modules_routes_r8.py::test_the_record_list_filters_by_field_owner_and_updated_day` holds the gateway rules and the tenant scope. `crmU9.test.ts` holds the field list, the chips, the request and the URL.

### 20.13 CRM-U6: stage order, win chance and the lane stat block

Owner, 2026-10-20: the board order and the win chance are two settings.

1. **The order never follows the probability.** An admin sets the order of
   the boards. A stage at 90% can sit before a stage at 10%. Mirror mode
   without an admin order uses the source position, then the pipeline place.
   *Amended 2026-10-27 by D137 and CRM-U11 (§20.15): Mirror mode without an
   admin order uses the place in the Zoho pipeline first, and no type group
   moves a column.*
2. **Every stage has a win chance.** Migration 288 adds `probability` and
   `ui_probability` to `crm_lead_statuses`. A won status holds 100 and a lost
   status holds 0, for both kinds (D-CRM-10).
3. **The lane header shows a stat block.** A deal lane shows the total and
   the weighted total with the win chance. A won lane says "booked, not
   forecast". A lost lane says "no forecast". An on-hold lane says "on hold".
4. **A lead lane shows the count and the expected conversions.** The
   expected number is count x win chance / 100, with one decimal.
5. **Settings.** Each row has Up and Down buttons and a plain type label.
   It also has a "Win chance" box and a labelled Save and Cancel. Delete asks
   first. The rules of a deal stage fold behind a "Rules" toggle. A strip at
   the top of each grid shows the stages in board order.

Fences (R7):

- `board.test.ts`: "sorts by the source position in Mirror mode with no admin
  order, not by probability", and the `expectedLeads` and `dealForecastLine` cases.
- `boardStages.test.ts`: "the lane stat block (CRM-U6)".
- `crmU6.test.ts`: the strip, the Up and Down buttons, the disabled win chance,
  and "keeps the probability out of orderLanes".
- `test_crm_migration.py::test_the_lead_probability_migration_is_expand_only`.
- `test_crm_routes.py::test_a_lead_status_carries_a_win_chance` and
  `test_crm_pipeline.py::test_a_lead_win_chance_keeps_the_won_lost_clamp`.

### 20.14 CRM-U10: the CRM's tabs in the phone's bottom bar

Owner, 2026-10-20: the phone had no way to move across the whole CRM from the
bottom bar. It held only "Menu". A member had to tap the title, find a row in
the drawer, and tap again.

1. **The bar names three lists and "More".** Three slots go to the lists that
   hold data. First come the built-in lists that hold records, in the order
   Deals, Leads, Contacts, Companies. Then come the custom modules, the
   biggest first. The built-in lists that hold nothing come last. So an org
   that lives in custom modules sees them in the bar. A built-in list that a
   module plays keeps the list's label and opens the module. The labels are
   the source's labels.
2. **"More" opens the whole rail.** It opens the same drawer as the title. The
   drawer holds Companies, the generic modules, Reports and CRM settings.
3. **"More" lights for any view that has no tab,** such as Reports, settings
   or a module. It shows the open-questions count of an admin.
4. **The page owns the list.** The page emits `cc-crm-nav` with the tabs, the
   active tab and the count. It emits `null` when it unmounts. `AppShell`
   draws what it gets, so the shell knows no CRM rule. A tap goes back as
   `cc-mobile-nav` with `crm:<id>`, and the page answers through `chooseView`.
5. **A tab is the current page for a screen reader.** `TaskTab` sets
   `aria-current="page"` on the active tab.

Fences (R7): `crmU10.test.ts` holds the tab rule, the wire and the three
source fences. It checks that `AppShell` draws only what the page emits.

### 20.15 CRM-U11: the stage settings are the board (owner report, 2026-10-27)

**Status.** ✅ Built 2026-10-28 on branch `crm-stage-order`, and the verifier gave PASS. Decision D137. Metorite: task #833 under
epic #477. The spec audit of 2026-10-27 checked it against the code at
72094831d and gave GO-NARROWED.

**Follow-up, task #838 (2026-10-30).** The stage menu of a record and the stage filter
chips follow the board order too. Both call `orderStageList` in `lib/board.ts`, which calls `orderLanes` with the places of the pipeline on screen. The reports funnel stays on `position`.

**Two scope rules from the audit.**

- **Native mode with two pipelines or more** keeps the read-only list and its
  note "Stage editing for several pipelines is not available yet." The new
  screen serves Mirror mode, and Native mode with one pipeline or none.
- **A Native stage that sits after Won or Lost** now shows there, because no
  type group moves it. Production holds two Native orgs on 2026-10-27, and
  each has only the six seed stages, in order. So no org changes, and no data
  fix runs.

**Gate.** AGENT-SAFE. No flag, no migration and no gateway change. The order
route (`PUT /crm/statuses/{kind}/order`) and the reset route
(`POST /crm/statuses/{kind}/order/reset`) exist. If the build finds that the
gateway must change, stop and report.

**The owner's report.** The deal stages were "very complicated" to set up.
The Kanban columns did not show "like it is currently showing up in ZOHO".
The owner asked for the Zoho order, or an easy setting.

**Measured on production, 2026-10-27 (Fracktal).**

- The pipeline "Fracktal Sales Pipeline" lists 12 stages in this order:
  Re-Evaluate, Confirmation and Advance, New Deal, Discovery Meeting, Sample
  parts, Proposal / Quote Sent, Negotiation/Review, Awaiting PO, PO Received,
  Closed Won, Payment Complete, Closed Lost.
- Five more stages are outside the pipeline: Meeting Scheduled (0 deals),
  Delivered & Installed (10), Discovery Meeting Done (4), New Lead (8) and
  Negotiation / Tendering (2).
- Each of the 17 stages has a `ui_position` equal to its place in the global
  Zoho picklist times 10. An admin saved the order once, and it was a copy of
  the picklist, not of the pipeline.

**Why the board was wrong.** Three causes:

1. With one pipeline, `resolvePipeline` returns null. The board sends no
   `pipeline_id`, and no lane has a pipeline place.
2. With a saved order, `orderLanes` reads `ui_position` and never the
   pipeline place. With no saved order, the place only breaks a tie of the
   global position (`lib/board.ts`).
3. `orderLanes` puts the open stages first, then on hold, then won, then
   lost. A drag in settings that crossed a group moved no column.

**Why the settings were hard.** Each row of `MirrorStatusGrid` holds a drag
handle, two arrows, the Zoho win chance, the Metorite win chance, a colour,
a hide box, a Rules toggle, Save, Cancel and "Reset to Zoho". The list holds
stages outside the pipeline with no mark. A separate read-only card lists the
pipelines. A strip repeats the order above the list. The list order is not
the board order, because of cause 3.

#### The order rule (D137)

`orderLanes(lanes, mode, places)` stays the one order. `places` maps a status
id to its place in the pipeline that the board shows. That is the chosen
pipeline, or the default pipeline when the board shows every deal. A lane's
own `pipeline_position` wins when the payload has one. The page builds
`places` from `GET /crm/pipelines`, which it reads already.

1. **No type group.** The open, on hold, won and lost groups go. A stage that
   Zoho no longer lists, and a hidden stage, still go to the end.
2. **Mirror mode, no saved order:** the place in the pipeline first. The
   stages with no place follow, by source position. Then the name.
3. **Mirror mode, a saved order:** `ui_position`. A row with none follows, by
   source position. Then the name.
4. **Native mode:** `position`, then the name.
5. **The Leads board:** the same rule, with no pipeline. Mirror mode with no
   saved order uses the Zoho picklist order.
6. **The win chance never moves a column.**

#### The Deal stages screen

The screen is one list, and the list is the board.

1. **Heading and one line.** "Deal stages". Then: "These are the columns of
   your Deals board, left to right. Drag a stage, or use its arrows, to move
   its column."
2. **Mirror mode: "Column order".** Two choices, "Same as Zoho" and "Custom".
   It shows "Custom" when the kind has a saved order. "Same as Zoho" asks first
   when a saved order exists: "Your custom order will be lost." It then calls
   the reset route. A move while "Same as Zoho" shows saves a custom order, and
   the choice then shows "Custom". Under it, one line: "Zoho owns the stage
   names. Your order, colours and win chances stay in Metorite. Nothing here
   changes Zoho."
3. **A pipeline picker** (`SelectButton`) sits above the list when the org
   has two pipelines or more. The read-only "Pipelines" card goes.
4. **The list.** Each stage of the kind once, in the order of `orderLanes`
   for the pipeline on screen, empty stages included. One row, one line: the
   drag handle, Up and Down, the colour dot, the name, then a tag only where it
   applies: "Won", "Lost", "On hold", "Hidden", "Not in the Zoho pipeline" or
   "Removed in Zoho". At the right: the win chance as text, such as "40%", and
   an "Edit" button. No input, Save, Cancel or Reset sits on a row.
5. **A move saves at once.** The row moves, then the order route saves every
   id of the kind. On a failure the row goes back, and the error shows. When
   the list shows a part of the stages (two pipelines), the stages on screen
   take their own slots of the full order in their new order, and each other
   stage keeps its slot. A pure function in `lib/settings.ts` does it.
6. **Edit opens a `Modal`** with the stage name as its title. It holds the
   colour, the win chance, "Show this column on the board" (the inverse of
   hide) and "Warn when a deal stays more than N days". A deal stage also keeps
   "Fields a deal needs to enter this stage", the checkboxes of
   `REQUIREABLE_FIELDS` (WS-26h). The move gate reads them, so they stay, in
   both modes. A lead status has neither. In Mirror mode, the win
   chance shows "Zoho: 40%" and a "Use Zoho's value" action. A won stage fixes
   the win chance at 100 and a lost stage at 0, with the reason in one line.
   Native mode adds the name, the type (Open, On hold, Won, Lost, each with
   one line of help) and Delete, which asks first. One Save and one Cancel.
7. **Native mode: "Add stage"** under the list opens the same `Modal`, empty.
   A new stage lands before the first won or lost stage.
8. **Lead statuses** use the same list and the same `Modal`, with the Leads
   board as the board and no pipeline picker.

The OrderStrip, the inline inputs, the row buttons Save, Cancel and "Reset
to Zoho", and the Rules toggle go. Lost reasons do not change in this slice.

**Fracktal after the deploy.** Its saved order stays, because nothing
rewrites an admin's choice. The owner picks "Same as Zoho" once to get the
pipeline order.

#### Done when

1. A test of `orderLanes` with the Fracktal shape above gives the 12 pipeline
   stages in the pipeline order, then the 5 others in picklist order, with no
   saved order. With the saved order, it gives the `ui_position` order. No
   type group and no win chance moves a stage.
2. With one pipeline and no `pipeline_id`, the board orders by the places of
   the default pipeline.
3. The settings list and the board read the same function with the same
   input, so a move shows the same order in both.
4. The pure merge of a part order into the full order has tests: a move
   inside the part, a part at the start, a part at the end, and a part
   with gaps.
5. The four captures of `visual-review` (light mode, compact density, a
   changed accent, 390 px) of the Deal stages screen in Mirror mode and in
   Native mode, and of the Edit `Modal`.
6. `npx tsc --noEmit` passes, and `npx vitest run` passes on the CRM tests.
   The PR names each fence test that D137 changes, with the old rule and the
   new one.

Fences (R7): `boardStages.test.ts`, `board.test.ts`, `crmC3.test.ts` and
`crmU6.test.ts` change to D137. `crmU11.test.ts` holds the Fracktal case, the
merge cases and a source fence that no type group sits in `orderLanes`.

### 20.16 CRM-U12: plain words and no dead ends in CRM setup (2026-10-27)

**Status.** ✅ Built 2026-10-27 on branch `crm-u12-plain-words` (PR pending). Visual-review captures not taken. Metorite: under epic #477.

**Gate.** AGENT-SAFE. No flag, no migration and no gateway change. Copy and
small UI changes only. The layout of the settings sections does not change
here. The owner decides that layout first.

**Why.** Owner, 2026-10-27: the CRM setup must be "straightforward and easy
to understand for the person setting things up", and "not complex to
understand or overloaded". A read-only audit of the setup screens on
2026-10-27 found the items below in the code, with file and line evidence.

**Not in this slice.** `PipelineSettings.tsx` (CRM-U11 owns it), the field
studio words that copy Zoho on purpose (Picklist, Lookup), the merge of
sections, the one inbox for AI proposals, and the draft of the Field map.

#### The changes

1. **First open (`FirstOpen.tsx`).** Remove the three disabled provider rows
   (HubSpot, Salesforce, Pipedrive) and their "Coming soon" badges. Put one
   muted line in their place: "HubSpot, Salesforce and Pipedrive come later."
   Replace "You can change this later in Settings" with the truth: "To change
   this later, you start over, and the CRM records are removed."
2. **The Native conversion card (`ConvertMappingCard.tsx`).** Its title is
   "When a lead converts", not "Field mapping". The Mirror Field map keeps its
   title.
3. **Fields, read only (`FieldsCard.tsx`).** Show the type with the labels of
   `lib/fieldStudio.ts` `TYPE_LABELS`, so one word names one type. Remove the
   "Zoho" tag that shows on every row. Make "Edit fields in Zoho" a link when
   the Zoho address is known (the helper the record page uses). A Native admin
   with no field editing reads: "Field editing is not on for your
   organization yet." No other dead end stays.
4. **Sync health (`SyncHealthCard.tsx`, `lib/syncHealth.ts`).** Business
   words in place of engine words:

   | Now | New |
   |---|---|
   | Entity | Records |
   | Skipped | Left out |
   | Not linked | No matching record |
   | Failed | Could not save |
   | Not mapped | Did not fit |
   | Partial read | Some missing |
   | Hold it | Pause syncing this |

   The details table shows five columns by default: Records, In Zoho, In
   Metorite, Difference and Sync. The other counts move into an expand on
   each row.
5. **The Field map (`FieldMapCard.tsx`, `lib/fieldMap.ts`).** "Stale" reads
   "Zoho changed this". "Target column" reads "Metorite field". The "Map"
   button reads "Add to draft", because it adds to a draft and applies
   nothing. CRM-U13 may remove the draft. Until then the label tells the
   truth.
6. **Dead code.** Delete `ComingSoonCard` (`SettingsCards.tsx`) and its
   tests.

#### Done when

1. Each change above is on screen, and no test asserts an old word.
2. `npx tsc --noEmit` passes, and `npx vitest run src/app/crm` passes, except
   the six known CRLF failures (layoutBoundary ×2, railSessions, emailLink,
   reportsLiveOverview ×2).
3. A grep of `src/app/crm` for the old words of item 4 and item 5 finds none
   in a string that a user reads.
4. The `visual-review` captures (light mode, compact density, a changed
   accent, 375 px) of First open, Fields and Sync health. If a screen cannot
   draw without a Zoho-mirrored org, the PR says so and shows what it could.

Fences (R7): the tests that hold each changed string. In build mode no new
fence file is needed (`engineering_practice.md` §7a).

### 20.17 CRM-U13: five sections, one list for the AI, one-step Field map (2026-10-27)

**Status.** 📝 Specified 2026-10-27. Decision D134. Waits for CRM-U11 and CRM-U12 to merge, because it changes the same screens. Not yet audited.

**Gate.** AGENT-SAFE. No flag and no migration. A gateway change is not expected. The audit confirms it per slice.

**Evidence.** The read-only audit of the CRM setup screens, 2026-10-27. It counted 11 rail rows for a Mirror admin and five or six places where the AI asks for an approval, with no "done" signal.

#### The sections (D134.1)

| Section | Who | What it holds | From today |
|---|---|---|---|
| Connection | admin | The Zoho link and its state, Sync now, sync trouble, and who can open the CRM. "Advanced" folds the record counts, the module table and holds, the runs, the credits, Disconnect, the two switches to Metorite (§3.4) and Start over | Setup and sync, Sync health, Access |
| Needs your input | admin | Each thing the AI asks, in one list, with a count on the rail | Open questions, Suggestions, the Field map proposals, "Your choices in the chat" |
| Fields | admin | Mirror: each Zoho field and where it shows in Metorite, one row each, with one control. Native: the field studio, and a tab "When a lead converts" | Fields, Field mapping |
| Pipeline | each member reads, an admin changes | Three tabs: Deal stages, Lead statuses, Lost reasons | three sections |
| AI rules | each member | Today's Business rules, renamed | Business rules |

- A member sees Pipeline and AI rules.
- A Native admin sees Connection (the mode and the access), Fields, Pipeline and AI rules.
- The main view of Connection drops the rows "Mode", "Data centre" and "Connected by". They move into "Advanced".
- "Sync now" and the last sync show once, in Connection.
- Until the setup is done, Connection opens first and shows three steps with a done mark on each: Connect Zoho, Review what the AI found, Choose who can open the CRM. After that, an admin lands on "Needs your input" when it holds an item, else on Pipeline.
- `lib/settingsSections.ts` keeps each old id as an alias of its new section (`crmC1.test.ts` fences the ids).
- **Change history** is a sixth section (CRM-M1, `crm_conversational.md` §8). It is for an admin, in both modes, last in the rail. U13 keeps it as a section of its own.

#### Needs your input (D134.2)

1. One list. Each item is one card: one question in one line, the AI's suggestion as the highlighted choice, "Other…" and a "Why?" fold that holds the reason and what the answer changes.
2. The list shows three items, then "Show more".
3. The main button "Accept the AI's suggestions" accepts the suggestion of each item in the list, through the existing routes. It reports how many it accepted and how many need a person, because they have no suggestion.
4. Each accepted item shows in "Your answers", where an admin can change it or undo it.
5. A suggestion of a module (CRM-Q20-2) is a card of the same list, with its preview.
6. A Field map proposal is one line: "Zoho field X fills Y", with Accept and Change.
7. A member's choice in chat waits here for an admin, with Confirm and Change.
8. "Run the AI analysis again" sits once, in a "More" menu of the section.

#### Fields and the Field map (D134.3)

1. A pick applies at once. The client sends the draft and its approval as one action, through the routes that exist (`POST /crm/mapping/plans`, then the approve). The toast says "Saved. The next sync fills it."
2. The Draft box, its words and the second press go. The rule-by-rule Approve and Reject go too, because "Needs your input" holds the proposals.
3. "Change history" opens the versions. "Go back" restores one, and asks first.
4. Mirror rows: the unmapped fields first, then the mapped ones. Each row shows the Zoho field, where it shows in Metorite, a status in plain words, and one control.

#### Slices

| Slice | What | Size |
|---|---|---|
| CRM-U13a | The five sections, the aliases, Connection with "Advanced", the setup steps, Pipeline tabs, AI rules | L |
| CRM-U13b | Needs your input, with accept-all and "Your answers" | L |
| CRM-U13c | The Field map in one step, and Fields merged | M to L |

U13a goes first. U13b and U13c can run side by side after it.

#### Done when (each slice adds its own after the audit)

1. A Mirror admin sees five rail rows, a member two, and a Native admin four. Each old `?section=` link opens the new section.
2. One press of "Accept the AI's suggestions" accepts each item that has a suggestion, and the count on the rail falls to the items that need a person.
3. One pick on the Field map saves it, and "Change history" lists it as a new version.
4. The four `visual-review` captures (light mode, compact density, a changed accent, 390 px) of each new section.

### 20.18 CRM-U14: the order of the cards on the Deals board (2026-10-28)

**Status.** ✅ Built 2026-10-28 on branch `crm-u14-card-order`. Not merged. Not deployed.

The owner saw the cards of a Deals column in a different order from Zoho. The cause: a mirrored deal held the import time in `status_changed_at`, so the default order was close to random. Zoho's own `Stage_Modified_Time` sat unused in `custom`.

What the slice does:

1. The Zoho deal mapping sets `status_changed_at` from `Stage_Modified_Time` on each upsert. A deal with no value keeps the stored clock.
2. Each sync run repairs the rows stored before this change. The step is `crm_sync/engine.py` `_restamp_stages`. It writes through the fenced door `core.restamp_deal_stage_from_source`, 500 rows a batch, 20 batches a run, Zoho rows only. A repeat writes nothing. No migration.
3. "Board options" gets "Sort cards": Recently moved (default), Recently changed, Closing date, Amount and Next step. `?card_sort=` takes `stage_age`, `recently_changed`, `close_date`, `amount` and `next_activity`. Any other value is a 422.

Fences: `tests/unit/test_crm_stage_card_order_r8.py` (R8), `tests/unit/test_crm_upsert_from_source_fence.py` (the new door is sync-only).

Known gap: some tenants send no `Modified_Time` on Deals (see `crm_sources/zoho/client.py`, `list_changed`). For them `ext_modified_at` is NULL. "Recently changed" then uses `updated_at`.

### 20.19 CRM-U15: plain everyday screens (2026-10-29)

**Status.** ✅ Built 2026-10-29 on branch `crm-u15-plain-screens`. Not merged. Not deployed. Frontend only.

The owner asked for a CRM that is "straightforward and easy to understand". The code audit of 2026-10-28 found five problems on the daily screens. This slice fixes them.

1. **One clear Mirror line.** A thin strip under the app bar says once: "This is a read-only copy of your Zoho. You can add notes, calls and tasks here. Create and edit records in Zoho." Native shows nothing. A field row has no lock icon. A click on a locked value shows "Edit this in Zoho." New and Convert stay on screen, greyed out, with the reason "Create records in Zoho" and "Convert leads in Zoho". A card that cannot move stays undraggable. Notes, calls and tasks stay open. Files: `MirrorBanner.tsx` (`MirrorNote`), `LockedValue.tsx`, `FieldsPanel.tsx`, `FieldInput.tsx`, `page.tsx`, `lib/connect.ts`. Fence: `crmU15.test.ts`, "part A".
2. **A pencil in Native.** An editable field row in Native shows a pencil on hover and on keyboard focus. The tick and X still save. There is no save on blur. Files: `FieldsPanel.tsx`. Fence: `crmU15.test.ts`, "part B".
3. **Plain words.** These change: the Convert dialog, the board hint, and "Not in Zoho" (was "Only in Metorite"). The filter groups are "Dates / Choices / Numbers / Other". Each Reports block has one short line. Its method sits behind an info icon. Zoho labels stay (D133). Files: `ConvertModal.tsx`, `KanbanBoard.tsx`, `Reports.tsx`, `lib/connect.ts`, `lib/filterFields.ts`. Fence: `crmU15.test.ts`, "part C".
4. **No stale or doubled controls.** The dashed end-of-board "New deal" tile is gone. The hint names "Board options". The stale "+" comment is gone. No lane quick add. Files: `KanbanBoard.tsx`, `page.tsx`. Fence: `crmU15.test.ts`, "part D".
5. **Loading and error.** A list and a board show a skeleton on the first read. The error banner has Retry. A failed board read clears the lanes, and the board says "The board did not load." Files: `RecordList.tsx`, `KanbanBoard.tsx`, `page.tsx`, `lib/store.ts`. Fence: `crmU15.test.ts`, "part E".

Left out on purpose: a lane quick add and the settings screens (CRM-U13). The strip has no Zoho link, because no page-level address exists. The record sheet keeps its own link.

### 20.20 CRM-U16: a deal gets its company and contacts (2026-10-29)

**Status.** ✅ Built 2026-10-29 on branch `crm-u16-deal-pickers`. Not merged. Not deployed. Frontend only. The gateway already takes `company_id` on a deal and a contact, so no gateway change was needed.

The audit of 2026-10-28 found that "Add a deal for a company" could not be finished. The New deal form had no Company or Contact. The deal page showed no Company. The Related tab could star and remove a contact, but not add one. This slice closes all four gaps.

1. **One picker.** `RecordPicker.tsx` is one search box with the shared `OptionList` under it. The member types, and the hits open at once. Down and Up move, Enter picks, and Escape closes the list only. The list opens below the box. A held value adds one "Clear" row, and an empty picker has none. The placeholder is "Search companies…", with the CRM's own plural. The search is debounced and calls the list route with `?q=`. `lib/recordPicker.ts` holds the search and the link fields.
2. **New deal.** The form has a Company picker and a Contact picker. A company narrows the contact list to its own contacts first. Any other contact stays pickable. The form sends `company_id`. The store then attaches the contact as the main contact (`POST /crm/deals/{id}/contacts`). If the attach fails, the deal stays, and the error says so.
3. **New contact.** The form has a Company picker. It sends `company_id`.
4. **Deal page.** Company is a fact in the summary header and a row on Overview. In Native, the pencil opens the picker, and a pick saves `company_id`. In Mirror, the row is a locked value ("Edit this in Zoho."). The record page reads the company name with one read of the company, as it does for a contact.
5. **Related tab.** "Add contact" opens the contact picker, with the deal's company first. The first contact of a deal becomes the main one. Later contacts do not. A contact that is on the deal already is left as it is. Star and remove stay. Mirror shows none of it.
6. **Words.** The labels come from the CRM's own names for the entities (`GET /crm/mode` labels, CRM-Z10g). The default words are "Company" and "Contact".

Mirror mode offers none of these writes. The server guard (`assert_writable`) still refuses them. The golden file `__fixtures__/c4b-flag-off/create.html` changed on purpose, because the New deal form now has two pickers.

Files: `components/RecordPicker.tsx`, `components/QuickCreateModal.tsx`, `components/FieldsPanel.tsx`, `components/RecordSheet.tsx`, `lib/recordPicker.ts`, `lib/fields.ts`, `lib/store.ts`. Fence: `components/crmU16.test.ts`.

Left out on purpose: the duplicate warning (CRM-S5), "Create another", and a company picker on a lead.

### 20.21 CRM-U17: one way to save, one set of words, and three defects (2026-11-01)

**Status.** PR 1611 merged CRM-U17a on 2026-11-02. All five slices of CRM-U17b are merged: U17b-1 (PR 3496), U17b-2a (PR 3511), U17b-3 (PR 3575), U17b-2b (PR 3603) and U17b-2c (PR 3628). The last one merged on 2026-12-04. Owner choice, 2026-11-01: point 6 of the CRM UX brainstorm and the three defects come first. Metorite task #1318, under the CRM epic.

**Gate.** AGENT-SAFE. No flag and no migration. One gateway change: the label of one system field (`routes/crm/core.py:706`). Everything else is frontend.

**Evidence.** The read-only inventory of origin/main `fc1b5edb6`, 2026-11-01. CRM settings use nine save patterns. Two places open a modal on top of a modal. All three defects are real. `page.tsx` and `lib/` are under `workbench/control_plane/src/app/crm/`. A bare component name is under `src/app/crm/components/`, and `routes/` is under `apps/services/gateway/gateway/`.

**Slices.** U17a goes first. U17b follows, because it changes the same files.

| Slice | What | Size |
|---|---|---|
| CRM-U17a | The three defects, a refused edit keeps the input, no modal on a modal, one set of words | M |
| CRM-U17b | `SaveMark` and `useAction` (UXD-5 items 1, 2 and 8, task #908), and the CRM settings use them | M to L |

U17b sits on rung 3 "Work the deal" of §21.1. It has five slices. Each slice after U17b-1 changes only the screens of its row.

| Slice | What | Task | Tier | Review |
|---|---|---|---|---|
| CRM-U17b-1 | The shared parts: `SaveMark`, `useAction` and `failureWords`. No screen used them in that PR. ✅ Merged, PR 3496 | 1318 | STANDARD, Opus builder | Nothing to see |
| CRM-U17b-2a | Access and Record names use the parts. The two "saved" toasts go. ✅ Merged, PR 3511 | 4929 | STANDARD | The owner sees a preview first |
| CRM-U17b-2b | PipelineSettings: the order of stages and lost reasons, the Hidden boxes, Column order "Custom", and the rename of a lost reason. ✅ Merged, PR 3603 | 4930 | STANDARD | D200, after 2a |
| CRM-U17b-2c | The selects of "When a lead converts", the Sync health boxes, and the field studio order and Restore. ✅ Merged, PR 3628 | 4931 | STANDARD | D200, after 2a |
| CRM-U17b-3 | Business rules: "Remove" offers Undo. ✅ Merged, PR 3575 | 4932 | STANDARD | D200 |

#### CRM-U17a

1. **Native modules show in the rail.** `page.tsx:203` reads the modules in Mirror mode only, so a Native org gets no "More modules" group. Read them in both modes. The server already returns the Native modules that hold records (`routes/crm/modules.py:241-264`). Correct its old docstring at `:429`.
2. **No raw module name.** `lib/modules.ts:128-133` `moduleLabel` falls back to the API name. The fallback becomes a readable name: `service_requests` reads "Service requests". `ModuleRecordSheet.tsx:148` has its own raw fallback (`… || module`), and it takes the same readable name.
3. **Loading is not empty.** The statuses start as `[]` (`lib/store.ts:315-317`), and `loadVocabulary` has no loading state (`:359-370`). The store records "loading", "loaded" and "failed" for the vocabulary.
   - Until the first read lands, the stage list, the lead statuses, the lost reasons and the read-only lists (`SettingsCards.tsx:55`, `:124`) show a loading row.
   - A failed read shows its reason and Retry.
   - "No stages yet" and the other empty lines show only after a read that returned no rows.
   - The loading, empty and loaded states keep one height (M1).
4. **A refused stage edit keeps the input.** `saveStatus` re-reads in `finally` (`lib/store.ts:820-823`). The new object then fails the draft base check (`lib/settings.ts:420-422`), and the boxes snap back. After a refusal, the draft stays. The reason shows next to Save.
5. **No modal on a modal.**
   - The stage delete confirm (`PipelineSettings.tsx:1185`) and the field retire confirm (`FieldStudio.tsx:600`, `FieldStudioFieldDialog.tsx:445`) open inside another Modal. Each becomes a confirm step in the same Modal, or the first Modal closes before the confirm opens.
   - The answer of the sum picker (`OpenQuestions.tsx:725`) and "Use" in the suggestion preview (`Suggestions.tsx:109`) raise a toast while their Modal is open. `components/ui/Toast.tsx:102-110` forbids that. The Modal closes first.
6. **One set of words.**

   | Now | New | Where |
   |---|---|---|
   | Probability | Win chance | `components/FieldsPanel.tsx:146`, the system field label at `routes/crm/core.py:706`, the messages at `lib/settings.ts:201`, `:206-208`, `:328` |
   | hidden, Hidden, "Show this column on the board" | Hidden, and the box "Hide on the board" (checked means hidden), with the hint "A hidden stage still shows while it holds a deal." | `PipelineSettings.tsx:837-842`, `:1368`, `FieldsCard.tsx:128` |
   | "The server refuses…", "the order shown is the server's", "not set up on this server", "The server restarted…" | Words that say what happened and what to do, with no "server" | `PipelineSettings.tsx:1188`, `lib/settings.ts:153-154`, `lib/syncHealth.ts:159`, `:163`, `lib/cutoverSwitch.ts:200` |
   | `Gateway error ${status}` | "That did not work. Try again." with no status code | `lib/api.ts:124`, the fallback of every CRM refusal that has no detail |
   | A raw type id (`textarea`, `multiselect`) | The `TYPE_LABELS` word, through `typeLabel` | `FieldMapCard.tsx:314`, `ConvertMappingCard.tsx:91`. The fallback of `lib/fieldStudio.ts:96` becomes readable too |
   | A raw id (`max_dwell_days`, a JSON list of keys, `won`, `lost`) | The field's label, and "Won" or "Lost" | `lib/settings.ts:206`, `:222`, `:232`, `components/StatusPill.tsx:197-199` |

   Kept on purpose. "Retire" in the field studio is a different act: the field leaves every form and list. "Pause syncing this" is a different act too. "Picklist" and "Lookup" copy Zoho (U12). The words of the Field map draft and its "column" stay, because CRM-U13c rewrites that card.

**Done when (U17a).**
1. In a Native org whose custom module holds records, the rail shows the module under "More modules", with its label.
2. No title, subtitle or list label shows a raw API name.
3. On a slow network the stages page shows a loading row and never "No stages yet". A failed read shows its reason and Retry.
4. A refused stage edit keeps every typed value, and the reason shows next to Save.
5. No Modal opens while another Modal is open, and no toast rises over an open Modal.
6. A grep of `src/app/crm` finds none of the old words of item 6 in a string that a user reads.
7. `npx tsc --noEmit` passes. `npx vitest run src/app/crm` passes, except the six known CRLF failures.
8. The `visual-review` captures (light mode, compact density, a changed accent, 390 px) of the stage settings, the rail with a Native module, and the stage delete confirm.

#### CRM-U17b

1. **The shared parts.** Build `SaveMark` (`src/components/ui/SaveMark.tsx`) and `useAction` (`src/lib/useAction.ts`) to the contract of `DESIGN_SYSTEM.md` §12, plus the one helper that turns a failure into words (UXD-5 item 8). They are UXD-5 items 1, 2 and 8. The rest of UXD-5 stays in task #908.
   - `SaveMark` shows "Saving…" after 300 ms, then "Saved ✓", and fades. A failure sits in its place with Retry.
   - A reversible change registers its undo in `lib/undo.ts`. Ctrl+Z undoes it, and the SaveMark shows "Undo" while "Saved ✓" shows. This puts Undo where the eye is (§12 beat 3), and no toast rises for a change that is on the screen.
   - The failure helper is `failureWords` in `src/lib/failureWords.ts`. It never gives a status code, "Gateway error", `String(err)` or a stack. It never gives the message of an error that the platform made, such as a `SyntaxError` from `JSON.parse` or a browser `DOMException`. Its constructor is native code, and an app error such as `CrmError` is not. It never gives database text, a file path, a token or a bare address. Its default is "That did not work. Try again."
   - The five old helpers. `ruleError` (`lib/rules.ts`) folds into `failureWords` at U17b-3, and it keeps its `CrmError` rule. A `CrmError` shows its message through `failureWords`. Any other error shows the fallback. The message of `errorPart` (`lib/fieldStudio.ts`) folds in at U17b-2c, and its place logic stays. `errorMessage` (`integrations/lib/connections.ts`) stays, because it reads a stored sync code. `describeError` (`src/lib/layoutBoundary.ts`) stays, because it words a page crash. `src/lib/chatTurnFailure.ts` stays, because chat takes its words from a server code. U17b-1 changes none of them.
   - One label for a failed act: "Try again". Each failure sentence ends with it (`DESIGN_SYSTEM.md` §10), and the CRM uses it. "Retry" in this section means that act.
   - The failed SaveMark grows with its reason. The reason can have 300 characters, so the mark clamps it to four lines, about 88 px with the button. The `title` and the live region keep the full words. Each screen of slices 2a to 3 lets the row grow, and never fixes its height.
   - Each undo entry must be idempotent. The SaveMark Undo can run an older entry in place, and a later Ctrl+Z can run it again (`stepBackTo` in `lib/undo.ts`).
   - `useAction` holds the 300 ms rule. `Button loading` still shows at once, because each caller of `Button` depends on it.
2. **The CRM settings use them.** Each control that saves on change shows a SaveMark beside it. These are Access, the order of stages and lost reasons, the Hidden boxes, Column order "Custom", the selects of "When a lead converts", the Sync health boxes, the field studio order and Restore, and the rename of a lost reason.
   - A reversible change offers Undo.
   - A failure shows in the SaveMark and keeps the input.
   - The page banner shows only when a page fails to load.
   - The toasts "Access saved" and "Record names saved" go, because the SaveMark shows the result.
   - Each CRM settings section has its own undo scope, `crm:settings:<section>`. Before U17b-2a no CRM file claimed a scope, so a stack from Projects or Email stayed alive in `/crm`. Slices 2a to 3 repair that.
   - **Built, U17b-2a (2026-12-02).** The Access select and the Record names Save button each have a `SaveMark`. The write path is unchanged: `saveAccess` and `saveRecordNames`, with one `put` function that the Undo and the redo also call (`lib/saveUndo.ts`). Undo writes the stored value again, so it is safe to run twice. Undo has no conflict check: it overwrites a change that another admin made in between, as in Projects. A failed save shows its reason and keeps the typed names. The Access select shows the stored rule again, because that write is not optimistic. Try again repeats the write. `app/crm/page.tsx` claims one scope (`lib/undoScope.ts`). U17b-3 changed it: the scope is `crm:settings:<section>` on the settings tab and `crm` on every other tab. The section is the one that the page draws. A change of section or tab clears the entries. `UndoProvider` has no unmount effect, so the claim lives at the CRM root. A failed Ctrl+Z undo shows a toast from the root, because `useUndo().error` has no other reader. The two saved toasts and their failure toasts are gone. Fence: `crmU17b2a.test.ts`.
   - **Built, U17b-2b (2026-12-04).** The stage order of deals and leads, "Column order" and the lost reason order have a `SaveMark`. So do each Hidden box and the rename of a lost reason. Each offers Undo. The specs are in `lib/saveUndo.ts`, and each goes through `keepInScope`.
   - One mark sits under each list, and one sits under each lost reason row. So a mark stays when a row moves. The controls are off while a write runs.
   - `settingsWrite` (`lib/store.ts`) runs each write and reads the lists again. A failed write sets no page banner. The store functions `orderStatuses`, `resetStatusOrder` and `reorderLostReasons` are gone.
   - An order Undo reads the list first (`restoreOrder`). It drops a removed row and keeps a new row after the row that it follows. With no saved order before, Undo gives the Zoho order back. "Same as Zoho" still asks first, and it also offers Undo.
   - Limits. The list mark is at the foot, so a move high in a long list can put it off the screen. A lost reason moves by drag only. The "Hide on the board" box of a stage sits in the Edit dialog, which has its own Save. Add and Delete stay as they were. Fences: `crmU17b2b.test.ts` and `crmU17b2bScreen.test.ts`.
   - What each control decides is in `lib/pipelineSaves.ts`. After a failed re-read, the next Undo puts back what the screen wrote.
   - A mark has its own line (`markLineClass`) and lies over nothing. An idle line has no height, so each row and header keeps its size from before this slice. The `SaveMark` stays mounted in that line, with its live region. A row grows while its mark shows, and the rows below it move back when the mark goes.
   - A failed mark scrolls its line into view, once (`revealFailedMark`). A write that runs or succeeds scrolls nothing. The scroll does not animate, and it stops above the ask bar of the shell.
   - **Built, U17b-2c (2026-12-04).** Each cell of "When a lead converts" has a `SaveMark`. So do each Sync box and "Pause syncing this". The field studio has one mark for the order, one for Restore, and one for retire and section delete. The specs are in `lib/saveUndo.ts`, and what each card decides is in `lib/cardSaves.ts`. The marks share `components/MarkLine.tsx`.
     - A cell write reads the map first and changes its own cell only. So an Undo keeps a later change of another cell. A cell with a broken target offers no Undo, because the route refuses that target as a new row.
     - An order Undo reads the layout first (`restoreLayout`). A Restore Undo retires the field again, and the records keep their values.
     - A change of record type tab clears the undo entries, also those of Record names in the same section. A mark shows only on its own tab.
     - The studio banner stays only for a refusal that comes after its dialog closed. Retire and section delete show their result in the mark, with no Undo.
     - "Sync now" and "Sync only" start a run and save nothing, so they keep their toasts.
     - A hold write offers Undo only when the key had a hold entry before it. With no entry, the mark shows "Saved ✓" alone, and Ctrl+Z writes nothing. So "Pause syncing this" never offers Undo. The reason: the route cannot remove an entry, and the auto-hold of the engine skips each key that has one. An Undo would turn off that protection, and the next run would import the module in full.
     - Limits. A cell mark goes when its section closes. The studio marks are at the foot of a long list.
     - Fence: `crmU17b2cScreen.test.ts`.
3. **Business rules.** "Remove" deletes a rule at once with no way back (`BusinessRules.tsx:129`). It offers Undo, which writes the rule again.
   - **Built, U17b-3 (2026-12-04).** "Remove" runs at once through `useAction` (`removeRuleSpec`, `lib/saveUndo.ts`). One `SaveMark` serves the card. It sits in the heading of the list that held the rule, so it stays when the last row goes. It shows the last removal only, and Ctrl+Z steps back through each removal, the newest first. The two Remove toasts are gone, and `ruleError` now cleans a `CrmError` through `failureWords`.
   - The create route takes the words and the scope only. So the rule that comes back has a new id, a new by-line and a new time, and it goes to the end of its list. Its origin reads as the settings, so "in the chat" or "on WhatsApp" is lost. Its slug comes from the words again, so it can differ for a rule that changed after its create.
   - A second Undo creates nothing, and a redo removes the new id. A failed create keeps the words and the scope for the next try. A full list (30 rules) refuses the Undo with its reason.
   - Limits. A create that lands but loses its answer can make a second copy on Try again. A failed Undo from the mark also raises the root toast. U17b-2a shipped this with the approval of the owner, so it stays a known limit.
   - The undo scope names the section, so Ctrl+Z on another section does nothing. The CRM root empties the stack when it unmounts (`leaveCrm`), so Ctrl+Z on People or Knowledge writes nothing. A write that lands after the member changed section or left records no Undo (`keepInScope`). One narrow case stays: an Undo that is running at that moment and then fails puts the old stack back (`createUndoRunner`). Fences: `crmU17b3.test.ts` and `crmU17b2a.test.ts`.

Left out on purpose. The stage edit Modal and the field dialog stay. The pipeline editor on the board (brainstorm point 3) and the form designer (point 4) replace them later. The two steps of the Field map stay for CRM-U13c.

**Done when (U17b).**
1. Unit tests for each beat of `useAction`: the 300 ms pending, Saved, Undo through `lib/undo.ts`, the rollback, Retry, the kept input, and one submit for each intent (M3).
2. Each control of item 2 shows "Saved ✓" after a save and its reason after a failure. Undo works through the SaveMark Undo button, and through Ctrl+Z when focus is not in a form control.
3. The `visual-review` captures of the SaveMark in its three states, in the four contexts.
4. These commands pass in `workbench/control_plane`:
   - `npx tsc --noEmit -p tsconfig.json`
   - `npx vitest run src/lib/useAction.test.ts src/components/ui/SaveMark.test.ts src/lib/failureWords.test.ts src/lib/undo.test.ts src/lib/uiGates.test.ts src/lib/theme/conformance.test.ts src/lib/theme/motion.test.ts`

Why done-when 2 names a form control. `isTypingTarget` (`src/lib/keyboard.ts`) is true for each input and select, a checkbox too. After a click on a Hidden box or a select, the focus stays there, and `UndoProvider` ignores Ctrl+Z. We keep `isTypingTarget` as it is. It is a shared seam with 8 calls in 6 files.

Fences (R7): the tests that hold each changed string and each beat. In build mode the slice adds no new fence file (`engineering_practice.md` §7a).

## 21. The CRM UX plan (2026-11-30)

**Status.** 📝 Planned 2026-11-30, task 4590. This section plans work. A slice
is built only when its task says so.

**Owner ask.** Make the CRM a better experience, with navigation and filters
first. Compare it with Zoho, HubSpot and Odoo. Task 4590 holds the exact words.

**Evidence.** One research pass read the CRM code at `c8ddca7f0d` and the help
pages of the three products on 2026-11-30. Nobody ran the app. So each builder
makes a defect red before the repair. Each "no such thing" claim rests on a
narrow search, so check it again at dispatch.

### 21.1 The ladder (D211)

This ladder covers UX only. Its steps do not replace the rungs of the CRM
project, so its slices take no `Rung N` tag.

| Step | What a person can do after it | Slices (task) | Demo task |
|---|---|---|---|
| **0** Repair | The Leads board obeys its search. The phone sort works | UX-1 (4598), and the sort part of UX-2 (4599) | none |
| **1** Find fast | Filter, save a view, see its count, move with the keys | UX-2 (4599), UI-1a (4600), UI-3 (3707), X9 (4601) | 4604 |
| **2** Filter by anything | Filter by any field and operator, from a sidebar | Q34-4b (3711), UI-1g (4622), UI-1 (3705), UI-2 (3706) | 3704 |
| **3** Work the deal | Related lists, a shaped board, a clear save, a phone | UI-4 (3708), UI-5 (3709), U17b (1318), X8b (4602), X10 (4603) | 4605 |

**Later, one line each.**

- An activities view, CRM-X5. It waits for follow-ups in the task store
  (task 663).
- Bulk select, owner change and stage change (task 2735). It is tier HIGH, and
  it changes the gateway.
- Reports that open the deals behind a bar, CRM-X11.
- Pipeline health and idle days, CRM-I1 (task 1435).
- Recent and favourite records, and counts on the rail.
- Pipelines: tasks 2043 to 2046 already own them.

### 21.2 The gaps, ranked

The letters point to §21.5.

| # | Gap | What the others do | What we do today | Slice |
|---|---|---|---|---|
| 1 | The Leads board drops search and "Converted" | Filters apply on a board (H4) | `loadLeadBoard` sends neither | UX-1 |
| 2 | Filters take one value and a few shapes | Text, number, date and empty operators (Z1, H1). Operators by field type (O1) | One value, equals, and a date from and to | UI-1a, UI-1, UI-2 |
| 3 | A saved view shows no count | Not verified | Chips with save, share and delete | UI-3 |
| 4 | An empty list gives no way out | Not verified | One grey line | UX-2 |
| 5 | Sort has two faults, and fixed mail and phone cells are plain text | Header sort (Z1), call and mail on a phone (H7) | "Default order" does nothing on a phone | UX-2 |
| 6 | A list has no row cursor | Shortcut hints and a command key (O3, H5) | `j` and `k` work inside a record only | X9 |
| 7 | A related list has no "View all" | Association cards (H8) | Counts and "Showing 50 of 73" | UI-4 |
| 8 | A board cannot be shaped | Card fields (H4), folded stages (O5) | Lane counts. The Deals board also sorts cards and hides empty stages | X8b |
| 9 | A phone board has no lane picker | Synced views and call actions (H7) | The phone list has two-line cards and a filter sheet | X10 |
| 10 | No bulk change | Mass update and bulk edit (Z1, H3) | No row selection | Later (2735) |
| 11 | No activities screen | Activities on a card and a list (O2) | The next activity shows on a card | Later (CRM-X5) |

UI-5 and U17b close no gap of this table. They finish older slices.

### 21.3 The slices

Every slice is AGENT-SAFE. Every UI slice takes the captures of the visual
review. A fence file below is new unless the row says so.

| Slice | Task | Tier | Done when | Fence |
|---|---|---|---|---|
| **CRM-UX-1** Leads board | 4598 | LOW | The Leads board draws the search box. Each lead lane request carries the search and "Converted". A lane reads past 50 leads | `crmLeadBoard.test.ts` |
| **CRM-UX-2** List polish | 4599 | LOW | An empty list offers a way out. "Default order" clears the sort. Deals sort by owner. Fixed mail and phone cells are links, as custom ones are | `crmListPolish.test.ts` |
| **CRM-UX-3** Deals board rail | 4627 | STANDARD | ✅ Built 2026-12-01, the owner approved option A. On the Deals board the CRM rail starts folded, the title bar toggle opens it, and the browser keeps the choice for each member and organization | `crmUx3.test.ts` |
| **CRM-UI-1a** Filter editors | 4600 | STANDARD | A member picks several picklist values. A date preset fills both ends | `crmUI1a.test.ts` |
| **CRM-UI-3** View counts | 3707 | STANDARD | Each chip shows its filtered total. A failed count shows no number. The slice states its request cost first | `crmUI3.test.ts` |
| **CRM-X9** Keyboard ✅ built 2026-12-01 on `crm-x9-mt-4ec80d84`, not merged | 4601 | STANDARD | `j`, `k`, Enter and `?` work in a list. Typing in a field moves nothing | `crmX9.test.ts` |
| **CRM-Q34-4b** One filter builder | 3711 | HIGH | `custom.<key>` of a module list goes through the one filter builder (CRM-Q34-4, §18.17). It does not change a core list | The task names it |
| **CRM-UI-1g** Core operators on custom fields | 4622 | HIGH | The core list, board, export and aggregate take `.has`, `.starts`, `.not`, `.empty`, `.from` and `.to` on `custom.<key>`, behind `CRM_CORE_FILTER_WORDS_ORGS`, with a real database test. The fixed columns are task 4639 | `test_crm_filter_ops_r8.py` |
| **CRM-UI-1** Operator editors | 3705 | STANDARD | The panel offers contains, starts with, not, one of, empty, number compare and date range | `crmUI1.test.ts` |
| **CRM-UI-2** Filter sidebar | 3706 | STANDARD | The sidebar and the chips write one view state | `crmUI2.test.ts` |
| **CRM-UI-4** Related lists ✅ built 2026-12-01 on `crm-ui4-mt-b17cb141`, not merged | 3708 | STANDARD | "View all" opens the filtered list, and the address keeps the filter | `crmUI4.test.ts` |
| **CRM-UI-5** Timeline and related filters ✅ built 2026-12-02 on `crm-ui5-mt-56431465`, not merged | 3709 | STANDARD | The builder first names the missing filter on the task. The type filter of the timeline is built (CRM-X4). Built: the task state filter (§21.3a) | `crmUI5.test.ts` |
| **CRM-U17b** One save mark (✅ merged: PRs 3496, 3511, 3575, 3603 and 3628) | 1318 | STANDARD | §20.21 states it | §20.21 |
| **CRM-X8b** Shape the board (built, §21.6) | 4602 | STANDARD | A member chooses card fields, folds a lane and sees one won and lost lane | `crmX8b.test.ts` |
| **CRM-X10** Phone | 4603 (X10a merged, §21.7. X10b built 2026-12-02, not merged, §21.8) | STANDARD | One lane with a picker, a stage move from the lane card with no drag, and "Log this call" with its composer in view | `crmX10.test.ts` |

**Order inside a step.** Build UX-1, UX-2 and UI-1a first, because they change
no gateway code. Then build UI-3 and X9.

**CRM-UI-3, as built (2026-12-01, task 3707, branch `crm-ui3-mt-314fabcd`).**
🔨 BUILT, not merged. Frontend only, with no flag. Round 2 follows the owner's
choice: the counts read again when the list or board reads.

- **The rule.** A chip never shows a number that can disagree with the list
  or board that the member just read. When the client cannot know that a
  number is current, the chip shows none.
- **The chips.** The default chip and each saved view of a core list or a module
  list show the `total` of their records. Each is one `GET` of the list route
  with `page_size=1`.
- **The triggers.** These events read the counts of the chips on screen again:
  - each read of the list, the deals board, the leads board or a module list,
    with an answer, a near-spelling answer or a failure (`recountAfterListRead`)
  - Load more of a list, because it shows the total of its own read
  - a CRM write, also a refused one, a Refresh and an assistant write
    (`dropCounts`)
  - a new set of chips, for example on the first open of a list
- **A save in a module card** reads the module list again, so its rows agree
  with the counts.
- **What shows during a read.** A trigger hides each number at once and starts
  a new generation. A count read that started before it never paints. So a
  chip shows no number until its new count comes. The page of one board lane
  is no trigger, because no total changes.
- **The request cost.** A round reads each count once: the default chip and
  12 saved views at most, so 13 requests at most. Two run at once in the tab.
  Chips with equal filters share one request. The triggers of one screen load
  make one round, 250 ms after the last trigger. The leads board reads each
  lane and then makes one trigger. A list has one round in flight and one
  queued at most. A read of an old round that did not start sends nothing.
  So one list read costs 13 requests at most. A list read 250 ms or more
  after a write costs a second round. Before it, the first round sends the
  reads that started, 13 at most. No timer polls.
- **A failed count.** It shows no number. A list read does not read it again
  for 30 seconds. A write and a Refresh read it at once. The client aborts a
  read that takes more than 15 seconds. A sign-out (`clearAll`) hides each
  number and refuses each answer from before it.
- **After a sync.** No count reads, because the list on screen is as old as
  the chips. The next list read reads both again.
- **The room of the number.** The number has its own width, so the pill keeps
  the normal gap of the button. A hidden count keeps the width of its last
  number, or of "0" before the first one. So the chips do not move when the
  counts read again. A first count of two or more digits widens its chip once.
  A chip that can never have a count keeps no room. `ViewChips` with no
  `counts` draws as before.
- **No number.** A pending or failed count shows none. A view shows none when the
  request cannot send each filter that it stores (`lib/viewCounts.ts`):
  - the gateway left a filter out of the read (`skipped_filters`)
  - the view stores `custom_words`, or a filter that the screen drops
  - a value holds a comma or an outer space
  - a stage on a board, on Contacts or on Companies
  - Converted outside Leads, or a Closing range outside Deals
  - a Created range in Mirror mode, a custom field that is gone, or a pipeline
    that is gone
  - a module view that stores more than a search
  - a module search that answers near spellings only
- **Found, not fixed.** `applyView` drops the owner, Updated and custom filters
  of a module view. The comment there is older than CRM-U9.
- Fence: `app/crm/components/crmUI3.test.ts`. A test fails when a trigger
  leaves the store, `ModuleList`, `call`, `useViewCounts` or `useCrmViewCounts`.

**The gateway limit of step 2.** A core list takes only equals, "one of" and the
date ranges today. Each other operator needs gateway work. Build UI-1g (task
4622) before UI-1 on a core list. Task 3711 covers `custom.<key>` of a module
list only. A module list takes the operator words on `field.<key>` only, behind
`CRM_MODULE_FIND_ORGS`. The CRM screen sends `custom.<key>`, which takes no
word.

**What CRM-UI-4 built.**

- A company has "View all" on its contacts and on its deals. A contact has it
  on its deals. The address holds `company_id` or `contact_id`.
- The list sends the same filter as the related list. It sends no
  `pipeline_id`, because a related list covers every pipeline.
- The filter draws as a chip that the member can remove. While it is on, the
  list has no board switch, no pipeline picker and no "Save view". A board
  cannot filter by a relation, and a saved view cannot hold one.
- Each related list shows "Last touched", from its newest `last_activity_at`.
  A list with no activity shows no line.
- The contacts of a deal have no "View all". The contact list route has no
  filter for a deal, so that link needs gateway work.

**What this table changes in section 19.2.**

- CRM-X8: UI-1a takes several picklist values. UX-1 takes "Load more" in a lead
  lane. The choice of lane sum stays open in section 19.2.
- CRM-X9: the keys that compose in the sheet stay open in section 19.2.
- CRM-X10: the phone list cards are built. X10 keeps the composer.
- CRM-U4: UX-2 takes the empty state of the list. The skeletons stay in CRM-U4.

### 21.3a CRM-UI-5 built note (2026-12-02, task 3709)

**Built.** The Tasks filter of the record timeline takes a second row: Any
state, Open and Done, each with its count. A filtered timeline shows "7 of 9
entries hidden by the filter" with a "Clear filter" button that resets both
rows. An empty filtered stream reads "No open tasks on this record", never
"Nothing logged yet".

**Why this filter.** CRM-X4 built the type filter (`Timeline.tsx`,
`filterTimeline`). The gap was the state of a task, because a member who opens
a deal asks what is still open.

A filter by author or by date needs no gateway change either, but it helps less. Zoho maps the member email of an entry,
so "Mine" would hide rows that the member owns. The related lists already hold
counts, "Showing 50 of 73" and "View all" (CRM-UI-4). The "View all" list takes
the filters of the list screen, so a related filter needs no second control.

**Where.** `narrowTimeline`, `taskStateCounts`, `hiddenLine` and
`filteredEmptyLine` in `app/crm/lib/timeline.ts`. `Timeline.tsx` draws them.
The choice lives in the component and resets with the record. No browser
storage, no gateway change, no migration and no flag. `page.tsx` does not change.

**Open.** Filter by author and by date range. A saved timeline filter.

### 21.4 Rules for each slice

1. Use the shared parts: `src/lib/savedViews/`, `ViewChips`, `filterModel`,
   `EmptyState`, `statusAccent` and the controls in `src/components/ui/`.
2. AI Studio also imports `src/lib/filterModel.ts`. Add a function, and keep
   `setCustom` as it is, because the CRM and its test use it.
3. The CRM chat tools are outside this plan (task 3957 and wave P-3,
   task 3678).
4. Two tasks touch the same screens. Task 4593 captures and repairs them.
   Task 2045 changes the Leads board.
5. The CRM board uses its own drag code. CRM-U3 owns the move to
   `src/lib/boardDrop.ts`. A slice that changes drag does that move first.
6. Projects has a shortcut sheet,
   `src/app/projects/components/ShortcutsSheet.tsx`. X9 moves it to a shared
   place, and it adds no second sheet.

**Owner question UX-Q7.** The first click on a name column sorts Z to A today,
on purpose, and a test pins it. Should a text column start A to Z?
*Recommendation:* yes, for text columns only. No slice changes it before the
answer.

### 21.5 Sources

"Page" means that the research pass read the page. "Search" means that it read a
search result only. Each was read on 2026-11-30.

| Key | Read as | Address |
|---|---|---|
| Z1 | Page | https://help.zoho.com/portal/en/kb/articles/list-view |
| H1 | Page | https://knowledge.hubspot.com/records/view-and-filter-records |
| H3 | Page | https://knowledge.hubspot.com/records/bulk-edit-records |
| H4 | Page | https://knowledge.hubspot.com/records/manage-records-in-board-view |
| H5 | Search | https://knowledge.hubspot.com/account-management/search-within-your-hubspot-account |
| H7 | Page | https://knowledge.hubspot.com/records/work-with-records-in-the-hubspot-mobile-app |
| H8 | Search | https://knowledge.hubspot.com/records/work-with-records |
| O1 | Page | https://www.odoo.com/documentation/19.0/applications/essentials/search.html |
| O2 | Page | https://www.odoo.com/documentation/19.0/applications/essentials/activities.html |
| O3 | Page | https://www.odoo.com/documentation/19.0/applications/essentials/keyboard_shortcuts.html |
| O5 | Search | https://www.odoo.com/documentation/19.0/applications/essentials/stages.html |

**Not verified.** Empty states and onboarding in all three products. Mobile in
Zoho and Odoo. The record page of Odoo. A second read of Z1 failed, so the Z1
claims rest on one read.

### 21.6 CRM-X8b: a board that a member can shape (task 4602)

**Status.** ✅ Built 2026-12-01 on `crm-x8b-mt-003fe88f`, not merged. The owner
approves the look before the merge. The slice is frontend only. It has no
migration, no gateway change and no flag.

**The interaction.** A member changes the board from "Board options" or from a
lane head. The board changes at once, and it keeps the change after a reload.

**What was built before this slice.** "Sort cards", "Empty stages", the rule for
a hidden stage, and "Show more" on both boards.

- **Card fields.** "Board options" opens the "Card fields" dialog, on the Deals
  board and on the Leads board. The standard fields are the card of before. A
  deal can add the closing date and the next step note. A lead can add the email
  and the phone. A card can add 4 custom fields at most. The name always shows.
  An overdue activity and "needs reason" always show.
  After review: the dialog returns focus to "Board options", a returned retired field cannot lift a card above 4, and the merged lane hides nothing on an empty board.
- **A folded lane.** Each lane head has a fold button, on both boards. A folded
  lane shows its name and its deal count, and no money. It still takes a drop.
- **Won and lost in one lane.** A choice in "Board options", off by default, on
  the Deals board only. One lane at the end holds a row for each won stage, then
  for each lost stage. A row shows the count and the figures that the gateway
  gave for that stage. The lane adds the counts, and it adds no money. A row
  takes a drop, and "Show deals" opens its cards and its "Show more".
- **A move to won or lost.** When cards can move, each won stage and each lost
  stage keeps its row, with or without a deal. A hidden stage keeps its old
  rule. An "On hold" stage stays a lane.
- **Where the choice lives.** The browser keeps it, under the key
  `metorite:crm:board-shape:<entity>:<email>|<organizationId>`. This is the seam
  of `emptyStages.ts`, `nextActivity.ts` and `boardRail.ts`. So the choice does
  not follow the member to a second browser. A saved view does not hold it.
- **Drag.** The drag logic did not change, so rule 5 of §21.4 does not apply.
  The three drop handlers moved into one function with the same body. A folded
  lane and each row of the closed lane use it. CRM-U3 still owns the move to
  `boardDrop.ts`.

**Open.** The choice of lane sum of CRM-X8 is not built.

**Fence.** `app/crm/components/crmX8b.test.ts`.

### 21.7 CRM-X10a built note (2026-12-02, task 4603)

**Built, not merged.** The phone part of CRM-X10. The lane picker and the stage
move from the lane card wait for CRM-X8b (PR 3374), which changes the board.

- A tap on a phone number still dials. The link holds digits only, as before.
- The tap also tells the record page. The page shows one line, "Called
  <number>?", with a **Log this call** button and a dismiss button.
- The button logs nothing. It opens the Timeline tab with the Call composer in
  focus. The member writes the note and logs it with a second tap.
- The composer scrolls into place after it takes focus, and again when the
  visual viewport resizes (the keyboard of a phone).
- The pending call lives in the state of the record page. No browser store
  holds it, and it ends when the page closes.
- A list cell has no record page around it, so its link only dials.
- No gateway change and no migration.

Fence: `src/app/crm/components/crmX10.test.ts`.

### 21.8 CRM-X10b built note (2026-12-02, task 4603)

**Built, not merged.** The board part of CRM-X10. It is frontend only. It has
no gateway change, no migration and no flag.

**The interaction.** On a phone, a member picks a lane from a list, and the
board shows that lane alone. The member opens "Move to…" on a card, picks a
stage, and the card moves at once.

- **Phone width** is `isMobile` of `ViewModeProvider` (under 768 px). The board
  draws the picker and one lane only then. The tablet and the desktop board
  draw as before, and a capture at 1440 px shows the same lanes.
- **The lane picker** is the shared `SelectButton`, as in the Projects filter
  row. It lists each lane with its name and its count. With "Won and lost in
  one lane" on, the last choice is that lane, with the sum of its counts.
- **The pick** lives in the state of the board. No browser store holds it. A
  lane that leaves the board (a filter, a hidden empty stage) gives the first
  lane.
- **A lane on a phone** fills the width (`fullWidth` of `BoardColumn`). It does
  not fold, and it has no fold button.
- **"Move to…"** is a `SelectButton` at the foot of each card. It lists every
  stage on the board except the current one and a hidden one. A won stage and a
  lost stage are in the list, with their type.
- **Same path as a drop.** A pick calls `onMove`, as a drop does. So the page
  runs `moveCard`: the lost-reason dialog and the required-field gate still
  run. A cancelled dialog moves nothing. A refusal by the gateway puts the card
  back and shows the error of the board, as a refused drop does.
- **Mirror mode and a record that Zoho owns** show no "Move to…". The rule is
  the one that sets `draggable` on the card.
- A tap on the list does not open the record.
- The rules are in `app/crm/lib/phoneLane.ts`.

**Open.** A stage that the board hides while it is empty is not in the list.
The desktop drop has the same limit. Nobody tested touch drag.

Fence: `src/app/crm/components/crmX10.test.ts`.

### 21.9 Task 4909 built note (2026-12-02): Tab reaches the Board options

**Built, not merged.** Frontend only. No gateway change and no migration.

The fault: the Board options panel portals to the end of the page. So Tab
went from the "Board options" button to "Export", and a keyboard member could
not reach a toggle in the panel.

- `AnchoredPanel` has a new prop, `containFocus`. It is off by default.
- With the prop on, the panel takes the focus when it opens. The focus goes
  to the first control, or to the panel when it has no control.
- Tab and Shift+Tab move through the controls of the panel and wrap at
  each end. The focus does not leave the panel while it is open.
- Escape closes the panel, and the focus goes back to the button.
- A click outside closes the panel, and the focus stays where the click
  put it.
- "Card fields" closes the panel and opens its dialog. The dialog keeps
  the focus.
- `src/lib/panelFocus.ts` holds the rules.
- Only the CRM's Board options sets the prop. The other callers of the
  panel move the focus themselves, so their behaviour does not change.

Fences: `src/lib/panelFocus.test.ts` and `src/components/ui/AnchoredPanel.test.ts`.
