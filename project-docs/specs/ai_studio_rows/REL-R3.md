# REL-R3

Tier: STD

Gate: AGENT-SAFE. After REL-R1

## What

**The picker of a relation.** A member picks the linked record by its title, not by an id. Task 3384 holds the text.

## Done when

A member picks a record of the target object by its title in the Form. The picker lists only records that the viewer reads.

## Built (2026-12-01, tasks 3384 and 4746)

- `components/ui/SearchPicker.tsx` is the one search picker of a record. The CRM company and contact picker uses it too.
- A relation to an object of this app uses it in the Form. It reads `object:<to>.list` through the door, with `contains` on the title field of the target.
- A title field that is not text takes no `contains`. The picker then reads 50 records and keeps the names that match.
- "Change" opens the picker. A field of many links adds through it. No control of such a field asks for an id.
- The door cannot list a target of the form `<app>.<object>`. Since REL-R4b-2, a CRM core target and `crm.account` use the same control, and it searches the CRM list ([REL-R4b-2](REL-R4b-2.md)). `crm.product` and a held target keep the REL-R2 control.
- Since REL-R4c-3, a bare `task`, `person` or `project` that the app declares as no object uses the same control too. It searches Projects or People ([REL-R4c](REL-R4c.md)).
- A form that gets no `targets` keeps the REL-R2 control too. The workflow write form and the step player do not pass them yet. A form with no declared names keeps the id box of a bare core name.
- Fences: `components/ui/SearchPicker.test.ts`, `components/studio/relationPick.test.ts`.
