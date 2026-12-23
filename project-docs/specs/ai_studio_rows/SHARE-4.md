# SHARE-4

Tier: HIGH

Gate: AGENT-SAFE. Before the first caller of `run_as_read`

## What

**The run-as consent ends with the access (task 6555, decision of task 5036).** Today a member who leaves and comes back still has a consent stamp. Each writer that ends the access clears the stamp of that member in the same transaction. The member consents again when they come back.

The writers are a suspend, a remove and an override deny of `feature:studio`. A role change that drops the feature is one too. So is a group leave that takes the install out of view.

 The consent route keeps the router gate.

## Done when

R8, two orgs: each writer clears the stamp of that member only, and no stamp of another org. A rollback keeps it. A fence lists each writer of a membership, a role, an override and a group. It fails when a new one does not call the one helper
