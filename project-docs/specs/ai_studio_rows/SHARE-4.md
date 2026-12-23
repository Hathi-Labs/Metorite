# SHARE-4

Tier: HIGH

Gate: AGENT-SAFE. Before the first caller of `run_as_read`

## What

**The run-as consent ends with the access (task 6555, decision of task 5036).** Today a member who leaves and comes back still has a consent stamp. Each writer that ends the access clears the stamp of that member in the same transaction. The member consents again when they come back.

The writers are a suspend, a remove and an override deny of `feature:studio`. A role change that drops the feature is one too. So is a group leave that takes the install out of view.

The consent route keeps the router gate.

**As built.** `routes/admin/_run_as.end_lost_run_as` is the one helper. Each writer calls it before its first write and after its last one. The first call takes the org lock ahead of the member row, so a purge never deadlocks with it.

It also ends a consent that was stale before the slice. The helper reads the rows of the transaction, clears `run_as_consented_at` and keeps the name in `run_as`. It writes one audit row for each consent.

An edit of a role, an invitation of an active member and an add to a group call it too. The consent route and the run-as route ask for the right again under the org lock.

**No flag, on purpose.** The slice only takes a right away, and `run_as_read` has no caller in production. A flag would leave the hole open. **Known gap:** the My Day cache can show the old state for 10 minutes. The run itself refuses at once.

## Done when

R8, two orgs: each writer clears the stamp of that member only, and no stamp of another org. A rollback keeps it. A fence lists each writer of a membership, a role, an override and a group. It fails when a new one does not call the one helper
