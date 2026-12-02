# I1b

Tier: STD

Gate: AGENT-SAFE. After I1a. A flip of `STUDIO_CONNECTION_GATE_ORGS` is gate `enforcement-flip`, after the pre-check of I1a

## What

🔨 **BUILT, dark (2026-12-02), task 3204.** Rung 7 (D220). It adds no migration, no table and no new route. A workflow whose trigger needs a missing connection cannot publish (§8.1 rule 9).

**The editor.** A refused rollback or enable shows plain sentences, never JSON. `src/app/workflows/lib/refusalNotice.ts` joins the issue sentences of the 422, and it skips an entry with no text. The catch blocks of `onRollback` and `onEnable` in `src/app/studio/workflows/[id]/page.tsx` put the text in `refusal`. The page shows it in full on the notice line under the top bar, at each width.

**Where the editor shows it.** The top bar cuts a long `notice`, so the page never puts a refusal in the top bar. The line uses `text-destructive`, the colour of a refused save. Each action that clears `notice` also clears `refusal`, and a new workflow id mounts a new editor (`key={id}`). The issues belong to the version that the route makes live, so they never go on the draft canvas. The fence is `src/app/workflows/lib/refusalNotice.test.ts`.

**Where the names live.** A workflow names its connections in `data.config.connections` of its ONE trigger node, with the grammar of I1a. A top-level key would be lost, because the editor's `toGraph()` writes only `{nodes, edges}`. The version snapshot carries the trigger config, so I10 and IN-10 read the names there. ⚠️ `serialized.connections` is the list of EDGES of the run model. No reader takes the names from that key.

**The grammar.** `engine/graph.trigger_connection_issues` uses the constants of I1a (`CONNECTION_NAME_RE`, `MAX_CONNECTIONS`, `MAX_CONNECTION_SCOPES`). It refuses a value that is not a list, more than 32 names and a name twice. It also refuses an object key outside `name`, `as` and `scopes`, a bad `as`, and bad `scopes`. The code is `connections_invalid`, on the trigger node, and each cause has its own sentence with no echo of a value. The grammar is not behind the flag, so the editor badges and the Copilot see it too.

**The check.** `publish.refuse_unmet_connection` runs in publish (after `compile_graph`, before the INSERT), in rollback and in enable, because each one makes a version live. With the bound tenant off `STUDIO_CONNECTION_GATE_ORGS`, it returns at once and reads nothing, and an enable reads no version. A trigger with no name causes no read.

**The publisher.** The check reads `resolve.met_connections` in the bound org for the member who publishes the version. For a publish or a rollback, that is the caller, who becomes `published_by`. For an enable, it is `published_by` of the latest version, the version that the enable makes live. A member with no connected row does not meet a `member` need.

**A publisher who left.** An enable first asks `acb_auth.access.is_active_member`, the one reader of an active member, so a member that the org removed never meets a need. Their row can stay connected. When the database has no row for the live version, the enable gets 409 and writes nothing. When the member read gets no database connection in time (`IdentityUnavailable`), the enable gets 503 with a retry sentence and `Retry-After`. It never says that the publisher left.

**The refusal.** The rule is `resolve.first_unmet_need`, the one rule of I1a, and no second reader exists. An unmet `member` need gets 422 `graph_invalid` with the code `needs_connection` and one sentence for its route and reason. The name has passed the grammar, so it holds no space, no newline and no character outside ASCII.

**The sentences.** A publish says "This workflow names a connection that you do not have: `<name>`. It cannot publish until that connection exists." A rollback says the same with "It cannot go back to this version until that connection exists." A `reconnect` (a row that lacks a scope) on a publish or a rollback tells the caller to reconnect it in Integrations.

**The sentences of an enable.** An enable reads the rows of the publisher, so one sentence covers `missing` and `reconnect`, and it names no member. A publisher who left gets its own sentence.

**The org account.** Until I9b-2 gives an approval record, the check refuses each `org` need of a workflow. The owner decided this on 2026-11-14 (task 3169, `I9.md` points 1 and 2). Only a holder of `studio:publish` approves an org need, and never the publisher of the version.

**The org rule in the code.** A `workflows:publish` holder, a manager too, gives no such approval. So `publish.WORKFLOW_ORG_APPROVED` is False, and an `org` need refuses with the I9b-1 sentence (`invoke.ORG_APPROVAL_TEXT`), whatever the org rows hold. The approval test comes first, so the answer tells nothing of the scopes of the org account. A change of this rule is the one line of that constant, with its test. The I9b-1 sentence says "this app", and the spec chose it, so it stays.

**Not in this slice.** `refuse_live_arming` (STB-6c) and the Save route do not change.

**Tests.** `tests/unit/test_workflows_connections.py` is the hermetic half: the gate, the reads, refuse then publish, rollback, enable, a hostile name, the bound tenant and the grammar. `tests/unit/test_workflows_connections_r8.py` is the R8 half. It covers another org, another member, `needs_reconnect` and the org need of an owner and a manager. It also covers a disconnect, the version that an enable or a rollback makes live, and the org off the gate. The R8 suite is in `tests/fences.json` `r8.must_run`.

## Done when

The publish refuses a workflow whose trigger names a missing connection, with a path and one sentence, and publishes it after the connection is met. Rollback and enable refuse in the same way, for the version that each makes live. An `org` need fails closed until I9b-2. In an org off the gate, nothing changes and nothing reads the registry. R8: the set is the set of the member who publishes the version, in the bound org
