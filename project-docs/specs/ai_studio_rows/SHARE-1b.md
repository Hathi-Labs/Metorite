# SHARE-1b

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a. UI gate, D145 preview first

## What

**The screens of C8b, and the repairs that come before the flag (task 6551).** The audit of 2026-12-23 split this row in four. Build from the parts, and not from this row.

- [SHARE-1d](SHARE-1d.md): a person, a team or a share that goes loses its app roles. No screen.
- [SHARE-1e](SHARE-1e.md): a workflow of a member who does not own the app gets no writer, no record id and no changed keys. No screen.
- [SHARE-1f](SHARE-1f.md): the package read gains `can`, the blocks draw New, Edit and Delete from it, and a writer can attach a file.
- [SHARE-1g](SHARE-1g.md): the owner picks people and teams under "Who can edit". It needs the owner preview.

SHARE-1d and SHARE-1e must be on production before `STUDIO_APP_ROLES_ORGS` goes on.

## Done when

Each of the four parts is on main with its own proof. A member with a write role adds and edits a record in the installed app. A member with no role sees the read-only sentence and no write control
