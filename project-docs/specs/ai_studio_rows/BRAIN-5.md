# BRAIN-5

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6538

## What

**The builder offers the `studio_write` node.** The node exists, and `UNOFFERED_NODE_TYPES` in `routes/workflows/catalog.py` hides it. For an org on a new flag, the palette and the workflow helper offer it. They show the apps and the actions that the member may write. So a record change in one app writes a record in another app. The slice needs its own audit: who the write runs as, a loop of two apps, and the cap of writes for each run

## Done when

A record change in app A writes one record in app B through a published workflow, and the audit row names the run. A write past the rights of the run is refused. Two workflows that start each other stop at a cap
