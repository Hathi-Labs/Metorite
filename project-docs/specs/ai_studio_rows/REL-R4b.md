# REL-R4b

Tier: STD

Gate: AGENT-SAFE, with the UI gate. After REL-R2 (PR 3279), REL-R3 (PR 3321) and REL-R4a. **Status: Built dark 2026-12-02 (task 4776), behind the REL-R4a flag `STUDIO_CORE_NAMES_ORGS`. The captures wait.** No flag of its own and no migration

## What

🔨 **BUILT, dark (2026-12-02, task 4776).** **The render of a CRM name** (task 4776). Part of the split of [REL-R4](REL-R4.md).

A relation cell, the record title and the form show the CRM name from `names`. This binds `crm.lead`, `crm.contact`, `crm.company`, `crm.deal` and the alias `crm.account`. A `null` shows "Restricted". A CRM id with no key shows "Linked record". Each other dotted target keeps "Linked record".

**Scope.** `blocks.relationText` stays the one rule. A new module `lib/studio/coreTargets.ts` holds the closed lists, and `draftProblems.ts` re-exports them. The form control of a CRM target does not change in this row. REL-R4b-2 adds the picker.

**Non-goals.** No backend change. No picker. No name of a task, a project or a person (REL-R4c). No change of colour, typeface or control style.

**Known gaps.** A chart or a stat that groups by a relation shows the raw id (the known gap of REL-R2.md). The workflow write form shows typed ids.

**Files.** `workbench/control_plane/src/lib/studio/coreTargets.ts` (new), `blocks.ts` and `draftProblems.ts`, with `src/components/studio/relationNames.test.ts`.

**Rung and demo.** One rung with REL-R4a and REL-R4b-2.

## Done when

With `STUDIO_CORE_NAMES_ORGS` on, a Table, a Detail, a record title and a Form show the CRM name for each CRM id that the door names. A `null` shows "Restricted". With the flag off, each CRM id shows "Linked record". In these four places no raw id of a CRM target shows in any state.

Verify: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio`. Fence: `src/components/studio/relationNames.test.ts`.
