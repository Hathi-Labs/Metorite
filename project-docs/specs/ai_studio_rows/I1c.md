# I1c

Tier: STD

Gate: AGENT-SAFE. After I1a. A flip of `STUDIO_CONNECTION_GATE_ORGS` is gate `enforcement-flip`

## What

🔨 **BUILT, dark (2026-12-04), task 3205.** It adds no migration, no table, no route and no UI. A skill names its connections in `studio_skill_versions.body`, with the grammar of I1a. A skill with a missing connection does not load (§8.1 rule 9).

**The grammar.** `routes/studio/skills._precheck` refuses a `connections` of a body that breaks the grammar of I1a, with 422. It calls `engine/graph.trigger_connection_issues`, the one check of that grammar outside a manifest, and writes no copy. The sentence says "skill" where the check says "trigger", and it never echoes a value. Each writer of a version runs `_precheck`: a create, a new version, an undo and an AI repair. The grammar is not behind the flag.

**Why not the store.** `skills_store.check_body` imports no routes layer and no manifest validator (A2). `test_studio_skills_r8.py::test_the_store_has_no_update_of_a_version_and_no_route` fences this. So the check lives in the route, beside the store check.

**The load site.** `orchestrator/_tool_injection._turn_with_skills` loads the skills of a turn. `_connection_gated` runs after `skills_store.loadable_versions`, in the same tenant session, and before the MCP lookahead and `skill_packs.build`. `list_loadable` holds no body, so it cannot gate, and it does not change.

**The met set.** The set is the set of the member of the turn. `_connection_gated` reads `package_host/resolve.met_connections` with `viewer` set to the verified member of the run, never request input (R5). It reads once a turn, and only when a matched body names `connections`. The rule is `resolve.first_unmet_need`, the one rule of a connection need.

**The `org` need.** A skill is no approved org install. So an `org` need fails closed (`org_approved=False`) until I9b-2, as in I1a and I1b. An org row does not load the skill.

**The flag.** With the bound tenant off `STUDIO_CONNECTION_GATE_ORGS` (`studio_flags.connection_gate_on`), the gate returns at once, and the turn sends no statement more.

**The log line.** For each skill that the gate drops, the turn writes one `executor.skill_refused` line with `reason=needs_connection` and `unmet=<missing|reconnect|org_approval>`. The line holds no provider name. The member-facing line "Reconnect <provider>" belongs to I10c (task 3302, §8.1 rule 8).

**Known limit.** The route `/studio/skills/match` reads the heads only. So it can answer `matched: true` for a skill that the gate drops in a turn.

**Tests.** `tests/unit/test_studio_skills_routes.py` holds the grammar refusals, on the route and on `_precheck`. `tests/unit/test_skill_packs_r8.py` (R8) holds the load gate: a row of another member, and a row of org B, meet no need. An `org` need fails closed, and with the flag off the turn reads no registry row. Its header names mutations M7 to M9.

## Verify

```
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_skill_packs.py tests/unit/test_skill_packs_r8.py \
  tests/unit/test_package_skill_packs_r8.py tests/unit/test_skill_mcp_reach.py \
  tests/unit/test_skill_repair.py tests/unit/test_seamless_index.py \
  tests/unit/test_studio_skills_routes.py tests/unit/test_studio_skills_r8.py \
  tests/unit/test_studio_skill_match.py tests/unit/test_flag_reload.py \
  tests/unit/test_fence_lists.py -rs
```

The run must show 0 skips. A skip is not a pass.

## Done when

A skill with a missing connection is not in the tool pack of a turn, and a skill whose connections are met loads as before. R8: the set is the set of the member of the turn
