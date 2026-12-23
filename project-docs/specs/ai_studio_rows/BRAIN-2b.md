# BRAIN-2b

Tier: HIGH

Gate: AGENT-SAFE. Its own audit first. The flip is OWNER-GATE

Task: 6558

Rung: 1 of the group. After BRAIN-2.

## What

**Every published app can count and sum.** Few apps declare an aggregate action, so most apps refuse a sum in the chat.

- **The door.** A direct read posts `measures` or `group_by` to a declared plain `object:<name>.list`. The door then runs `_run_object_aggregate`. The plain list already gives the same rows, under the same row rules and hidden keys.
- **This amends STU-D4b**, where an aggregate needs its own declared action. The declared action stays valid.
- **The names.** A relation group gives the name of each record beside its id, only where the viewer may read that record.
- **The flag** is `STUDIO_RECORD_SUMS_ORGS` of BRAIN-2.

## Not in scope

A workflow read, the catalog schema, and a new publish or a new consent of an app.

## Done when

An app that declares only a plain list answers a sum by group, with the rights of the member. The audit row names the aggregate. A workflow read does not change. A member who may not read a customer gets the id and no name.
