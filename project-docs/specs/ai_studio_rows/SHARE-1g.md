# SHARE-1g

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1f. UI gate, D145 preview on task 6530

## What

**The dialog "Who can edit" (task 6601, from SHARE-1b).** The owner opens it from the app menu, and picks people and teams for each role. The role `+editor` shows as "Who can add and edit", and an app with no roles shows only that line. The dialog says that a role covers each action that the app declares.

- It reuses `CardMenu`, `Modal`, `SearchPicker` and `fetchDirectory` (`lib/rooms.ts`). No control is new.
- It reads and writes `/studio/packages/{id}/install/roles` through the BFF. That route joins `OWNER_ROUTES` in `viewerSurfaces.test.ts`.
- It says when an org install hides the roles of a team install, because only the widest install counts.
- A refusal shows the sentence of the server, such as an address that is no member.
- The dialog shows only when the flag covers the org. The chat twin is SHARE-1c, so `chat_parity.py` gets a gap row (task 6552).

Verify: `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`, and the parity tests of `chat_parity.py`.

## Done when

An owner gives a person and a team a role, and takes it back. A vitest covers the save, the refusal, the hidden team install and an app with no roles. The owner approves a preview on task 6530, with captures in light and dark, at 1440 and 390
