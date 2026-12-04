# REL-R4

Tier: HIGH

Gate: AGENT-SAFE. The owner answered on 2026-11-15 at 14:07 UTC: "In-process reads, CRM first". Task 3385 records it in comment 2ea33e91-5bbc-48e8-8d66-d8901964da4b. Task 3381 holds the same answer

## What

**The names of a relation to a core object.** REL-R1 gives no entry in `names` to a target of the form `<app>.<object>`. The owner decided how a core record gets its name and who may read it. The door reads the name in the process, through the open reader of the owning app, as the viewer. The CRM goes first.

§3.1 holds the rule. It names the closed list of the seven core targets and the alias `crm.account`. It also holds the spelling rule of the bare names `task`, `project` and `person`.

REL-R4 is split into four rows. Each row has its own file and its own index line in §14.

- **REL-R4a** (task 3385, HIGH, [row](REL-R4a.md)): the closed list in A2, and the CRM names in the door, dark behind `STUDIO_CORE_NAMES_ORGS`. Backend only.
- **REL-R4b** (task 4776, STD, UI gate, [row](REL-R4b.md)): the render of a CRM name in a relation cell, the record title and the form. After REL-R2 (PR 3279), REL-R3 (PR 3321) and REL-R4a.
- **REL-R4b-2** (task 4871, STD, UI gate, [row](REL-R4b-2.md)): the CRM picker of a core relation, in the create form and in Change. After REL-R4b.
- **REL-R4c** ([row](REL-R4c.md)): the names of a task, a project and a person, after REL-R4a. It is split into three rows in its own file.
  - **R4c-1** (task 4777, HIGH): the names of a task and a person. Built dark 2026-12-02.
  - **R4c-2** (task 4874, HIGH): the names of a project, through a new open reader of Projects. Built dark 2026-12-02.
  - **R4c-3** (task 4875, STD, UI gate): the picker of a task, a person and a project in the form. Built 2026-12-02.

## Done when

REL-R4a, REL-R4b, REL-R4b-2 and the three rows of REL-R4c are each done by their own row.
