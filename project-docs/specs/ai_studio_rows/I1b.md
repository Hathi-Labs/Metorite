# I1b

Tier: STD

Gate: AGENT-SAFE. After I1a. A flip of `STUDIO_CONNECTION_GATE_ORGS` is gate `enforcement-flip`, after the pre-check of I1a

## What

🔨 **BUILT, dark (2026-12-02), task 3204.** Rung 7 (D220). Backend only: no UI, no migration, no table and no new route. A workflow whose trigger needs a missing connection cannot publish (§8.1 rule 9).

**Where the names live.** A workflow names its connections in `data.config.connections` of its ONE trigger node, with the grammar of I1a. A top-level key would be lost, because the editor's `toGraph()` writes only `{nodes, edges}`. The version snapshot carries the trigger config, so I10 and IN-10 read the names there. ⚠️ `serialized.connections` is the list of EDGES of the run model. No reader takes the names from that key.

**The grammar.** `engine/graph.trigger_connection_issues` uses the constants of I1a (`CONNECTION_NAME_RE`, `MAX_CONNECTIONS`, `MAX_CONNECTION_SCOPES`). It refuses a value that is not a list, more than 32 names and a name twice. It also refuses an object key outside `name`, `as` and `scopes`, a bad `as`, and bad `scopes`. The code is `connections_invalid`, on the trigger node, and no message echoes a value. The grammar is not behind the flag, so the editor badges and the Copilot see it too.

**The check.** `publish.refuse_unmet_connection` runs in publish (after `compile_graph`, before the INSERT), in rollback and in enable, because each one makes a version live. With the bound tenant off `STUDIO_CONNECTION_GATE_ORGS`, it returns at once and reads nothing, and an enable reads no version. A trigger with no name causes no read.

**The read and the refusal.** For a trigger with a name, the check reads `resolve.met_connections` of the caller in the bound org, and applies `resolve.first_unmet_need`, the one rule of I1a. No second reader exists. An unmet name gets 422 `graph_invalid` with the code `needs_connection` (`invoke.NEEDS_CONNECTION`) and this sentence: "This workflow names a connection that you do not have: `<name>`. It cannot publish until that connection exists." The name has passed the grammar, so it holds no space, no newline and no character outside ASCII.

**The org account.** The check passes `org_approved=True`. Each of the three routes makes live a version that a holder of `workflows:publish` published, and that right is the org tier. So an `org` need is met by a connected org row of the bound org. A `member` need is met only by a connected row of the caller.

**Not in this slice.** `refuse_live_arming` (STB-6c) and the Save route do not change. A `reconnect` reason gets the same sentence as `missing`.

**Tests.** `tests/unit/test_workflows_connections.py` is the hermetic half: the gate, the reads, refuse then publish, rollback, enable, a hostile name, the bound tenant and the grammar. `tests/unit/test_workflows_connections_r8.py` is the R8 half: another org, another member, `needs_reconnect`, a disconnect, and the org off the gate. The R8 suite is in `tests/fences.json` `r8.must_run`.

## Done when

The publish refuses a workflow whose trigger names a missing connection, with a path and one sentence, and publishes it after the connection is met. Rollback and enable refuse in the same way. In an org off the gate, nothing changes and nothing reads the registry. R8: the set is the set of the publisher, in the bound org
