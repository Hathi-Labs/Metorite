# SHARE-5

Tier: HIGH

Gate: AGENT-SAFE

## What

**The org write lock (task 6556).** A record write takes one lock for the org (`objects_store._lock_org`), and a writer waits at most 1 s, then gets `store_busy`. Measure it first: 10 writers in parallel on one org, on one object and on ten objects. If they block each other, the lock covers the object, with the parents of a roll-up in one fixed order. The org caps (C10a) then use a counter row or a short org lock at the end of the batch.

## Done when

The numbers are in this row: p50, p95 and the count of `store_busy`, before and after. R8 runs 10 parallel writers. The org caps, a unique rule, a roll-up, an autonumber and a cross-object batch hold, and no deadlock occurs
