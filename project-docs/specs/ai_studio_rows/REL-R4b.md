# REL-R4b

Tier: STD

Gate: AGENT-SAFE, with the UI gate. After REL-R2 (PR 3279), REL-R3 (PR 3321) and REL-R4a

## What

**The render of a CRM name** (task 4776). Part of the split of [REL-R4](REL-R4.md).

A relation cell of StudioTable, the record title and the form show the CRM name from `names`. This binds a relation to `crm.lead`, `crm.contact`, `crm.company` or `crm.deal`. They show the same title for `crm.account`. A `null` shows "Restricted", as REL-R2 shows it for a target of the same app. The raw id shows nowhere.

**Scope.** The client reads `names` of REL-R4a as REL-R2 reads it. It adds no second render path. The picker of REL-R3 stays for a target of the same app. A core target keeps a plain id input in the form until a later row adds a CRM picker.

**Non-goals.** No backend change. No CRM picker. No name of a task, a project or a person (REL-R4c). No change of colour, typeface or control style.

**Files.** The client files of REL-R2 and REL-R3, read on the day of the build: `workbench/control_plane/src/components/studio/` (`StudioTable.tsx`, `StudioDetail.tsx`, `StudioForm.tsx`) and `workbench/control_plane/src/lib/studio/`.

**Rung and demo.** One rung, with REL-R4a. The demo: with `STUDIO_CORE_NAMES_ORGS` on for one pilot org, a member with the CRM opens a Studio app with a relation to a company. The table, the record and the form show the company name. A member without the CRM sees "Restricted" in the same places.

## Done when

A table, a Detail and a Form show the CRM name for each core id that the door names. A `null` shows "Restricted". The raw id of a core target shows nowhere. Four captures pass the UI gate (light, dark, compact, and beside the CRM).

Verify: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio`.
