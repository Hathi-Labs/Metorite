# SHARE-3a-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-3a-1 and SHARE-1g. UI gate, D145 preview on task 6530

## What

**The control (task 6700).** One dialog holds Everyone, Teams and People, for an owner with `studio:publish`. It reuses the parts of SHARE-1g.

- Before a save it shows the audience after the act. To remove Everyone brings back the older team rows with their roles.
- A new wide install starts with no roles. So the dialog says how many people lose a role.
- A share needs a kept app. The dialog offers Keep first.
- Each scope is one call. When one fails, the dialog names what was saved.
- A member with no right reads "Ask an admin".

It shows only behind a flag that defaults to off. Verify: `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`, and the suites of SHARE-3a-1.

## Done when

An owner adds and removes each kind, and each save writes the audit row of its route. The warning about lost roles shows before the save. The owner of Metorite approves the preview, in light and dark, at 1440 and 390
