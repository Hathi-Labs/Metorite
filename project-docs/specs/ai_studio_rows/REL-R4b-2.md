# REL-R4b-2

Tier: STD

Gate: AGENT-SAFE, with the UI gate. The owner preview gates the merge (D145). After REL-R4b. **Status: Built 2026-12-02 (task 4871). The captures and the owner preview wait.** No flag of its own and no migration

## What

🔨 **BUILT (2026-12-02, task 4871).** **The CRM picker of a core relation** (task 4871). The owner asked for it on 2026-11-15 and 2026-12-01 (task 3381). A member picks a lead, a contact, a company or a deal by name. `crm.account` picks a company.

**Scope.**

- `PickedControl` of REL-R3 takes a search function, so one control serves both kinds of target.
- The search of a CRM kind calls `api.listRecords` of `app/crm/lib/api.ts` with `q` and `page_size` 10, as the signed-in member.
- The CRM router checks the kill switch, `feature:crm` and the access rule. No new server route.
- The picker writes `{ id: <CRM record id> }`, the value that REL-R4a reads. The create form and Change both open it.
- An empty CRM name shows "(untitled)".
- A refused search shows "You cannot search the CRM." for a 403 and a 404 alike.
- A member without the CRM cannot pick, so a required CRM field blocks the save of that member.

**Non-goals.** No backend change. No client flag. No picker in the workflow write form or the step player. No picker for `crm.product` or a held target.

**Known gaps.**

- The workflow write form and the step player pass no `targets`, so they keep the REL-R2 control and its id box.
- `crm.product` and a held target, such as `crm.organization`, keep the REL-R2 control and its id box.
- A bare `task`, `person` and `project` kept the id box here. Since REL-R4c-3 (task 4875) they use the same control ([REL-R4c](REL-R4c.md)).
- A member without the CRM sees the refusal words and cannot pick a CRM record.
- The lead list of the CRM leaves out a converted lead by default, so the picker does not offer one.

**Files.** `workbench/control_plane/src/lib/studio/corePick.ts` (new), `relationPick.ts`, and `src/components/studio/StudioForm.tsx`, with `corePick.test.ts` and `components/studio/relationPick.test.ts`.

**Rung and demo.** One rung with REL-R4a and REL-R4b. With `STUDIO_CORE_NAMES_ORGS` on, a member opens a record, presses Change on a company link and picks a company by name. The table then shows its name.

## Done when

- For each CRM target and `crm.account`, the create form and Change open the search picker, and no control asks for an id.
- A pick saves `{ id }`, or a list for a field of many links.
- The picker lists only the records that the CRM list gives to the member.
- A member without the CRM gets the fixed refusal words.
- No hit and no error shows a raw id.

Captures: light, dark, compact density, a changed accent, at 1440 px and at 390 px, beside the CRM RecordPicker.

Verify: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio src/components/ui/SearchPicker.test.ts src/app/crm/components/crmU16.test.ts`. Fence: `src/lib/studio/corePick.test.ts`.
