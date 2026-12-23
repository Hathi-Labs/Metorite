# SHARE-1b

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a. UI gate, D145 preview first

## What

**The screens of C8b (task 6551).** The owner opens "Who can edit" from the app menu and picks people and teams for each role. An app with no roles shows one line: "Who can add and edit". The package read of a viewer gains `can`: the verbs of each object that the member may run. The renderer draws New, Edit and Delete from `can`, and not from `access: owner`. The server stays the only authority.

The upload of a file opens for a member with the write role. The route checks the installed field, the write grant and the hidden keys, and a member can open a file that they attached.

**A leaver loses the role, before the flag goes on.** A purge and a removal of a member take the address out of each `role_map` of the org. So a person who joins again with that address gets no role back. The purge fence of the `run_as` columns covers `role_map` too. The TypeScript twin (`draftProblems.ts`) refuses a role with the name `editor`.

## Done when

A member with a write role adds and edits a record in the installed app. A member with no role sees the read-only sentence and no write control. A vitest covers `can` for each block that writes. The owner approves a preview on task 6530 with captures in light and dark, at 1440 and 390. R8: an address that is purged or removed is in no `role_map` of the org, and org B keeps its own map
