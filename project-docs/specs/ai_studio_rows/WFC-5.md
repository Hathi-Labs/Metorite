# WFC-5

Tier: HIGH, because of the run path

Gate: AGENT-SAFE. The owner approved the run-time part on 2026-11-30 (D242 item 6a). Rung 1 of the ladder (D211), the rung that `WFC-2.md` names for the one AI step.

## Status

🔨 **BUILT (2026-12-01, task 4591), branch `wfc5-mt-bc19700d`.** The owner sees the demo after the merge (D200): a refused publish on the local stack.

## Narrowed by the owner, 2026-11-30 (task 4591)

The owner wrote: "I had earlier seen them in the AI Studio workflows as well. I think you can remove them from there as well." A read-only check of production on 2026-11-30 found 2 workflows, 0 published versions and no `agent` node. No graph names a retired assistant. So the "Upgrade to Ask Mira" action and the run-time wait of the first text are not needed. This row ends the keep of row J of `one_assistant_context.md` §10.4.

## Narrowed by the owner, 2026-11-30 (task 4591)

The owner wrote: "I had earlier seen them in the AI Studio workflows as well. I think you can remove them from there as well." A read-only check of production on 2026-11-30 found 2 workflows, 0 published versions and no `agent` node. No graph names a retired assistant. So the "Upgrade to Ask Mira" action and the run-time wait below are not needed.

**The narrowed slice:**
- A workflow accepts only Ask Mira (`catalog.OFFERED_AGENTS`) and the org's own dynamic agents. `known_agent_names()` holds no name of `RETIRED_AGENT_NAMES`.
- Validate and publish refuse a node that names a retired assistant, with the words "Use Ask Mira: Metorite retired this assistant."
- The run path refuses such a node with a failed step, and never hands it to a specialist.
- The inspector keeps its read-only "retired" label.

Tier HIGH, because of the run path. Fences: a validate test, a publish test, an R8 run test, and a test that `known_agent_names()` holds no retired name. This ends the keep of row J of `one_assistant_context.md` §10.4.

## What

**The retired assistants leave the AI Studio workflows.** The retired names are `catalog.retired_agent_names()`: the names of `_AGENT_REGISTRY` less `catalog.OFFERED_AGENTS`. The code derives the names, and a test pins them. Today they are `apis-config`, `app-builder`, `crm-assistant`, `email-assistant`, `projects-assistant`, `task-manager` and `whatsapp-assistant`.

- **Accept, not offer.** A workflow accepts Ask Mira and the org's own dynamic agents (`known_agent_names()`). The palette and the Copilot still offer Ask Mira only (WFC-2). This row does not widen the offer.
- **The refusal.** A graph can hold an agent node that names a retired assistant. Its Save, validate, publish and draft run each give the issue `retired_agent`. Its words are "Use Ask Mira: Metorite retired this assistant.", and it names the node id. The Save, the publish and the draft run answer 422 `graph_invalid`.
- **The run.** A stored version with such a node fails that step with the same words. The run ends `failed`, and `orchestrator.executor.run_agent` never runs.
- **The inspector** keeps its read-only "retired" label. `RETIRED_AGENT_NAMES` in the workflows `types.ts` stays equal to the registry less the offer.

**As built.**

- `engine/graph.py` holds the one copy of the words (`RETIRED_AGENT_MESSAGE`) and the code (`RETIRED_AGENT_CODE`). `copilot.RETIRED_AGENT_MESSAGE` is the same object.
- `graph.is_retired_agent` is the one compare. It ignores case and outer spaces, because the agent loader can find a repo by a name in another case.
- `validate_graph` and `compile_graph` take `retired_agents`. `_validate_node_config` gives `retired_agent` before `unknown_agent`, so the member reads the reason and not "not registered".
- `known_agent_names()` removes the retired names after the union. So a dynamic agent with a retired name cannot add it back. When the registry does not load, it answers an empty set.
- `crud.refuse_retired_agents` runs on each Save that holds a graph, before the session. It reads any graph shape (`graph.retired_agent_nodes`). The other problems of a draft stay as badges.
- The validate route, the publish, the rollback warnings, the draft run and the Copilot pass `retired_agents`.
- `service._refuse_retired_agent` runs first in `_agent_runner`, before the billing member read and `run_agent`. It reads only the static registry, so it needs no tenant. If the registry does not load, the step fails.
- The Copilot keeps a stored step of an org agent only. A retired step gets the issue of the validator, stored or new. The prompt tells the model to say so in its reply, and to change such a node only when the maker asks. The chat tool `studio_workflow_build` refuses a stored retired step before its card, through that issue.

**Anchors (branch `wfc5-mt-bc19700d`, 2026-12-01).**

- `catalog.py`: `OFFERED_AGENTS` :42, `retired_agent_names` :197, `known_agent_names` :213.
- `engine/graph.py`: the words :46-47, `is_retired_agent` :191, `retired_agent_nodes` :205, the check :646.
- `crud.py`: the Save :277, the validate route :422, `refuse_retired_agents` :427.
- `publish.py` :127 and :259. `runs.py` :88.
- `service.py`: `_refuse_retired_agent` :320, the call :345.
- `copilot.py`: `retired_agent_issues` :425, `_apply_round` :530. `types.ts` :154.

**Non-goals.** No "Upgrade to Ask Mira" action. No rewrite of a stored graph or a stored version. No table that maps a retired name to a pack. No change to the offer, no front-end change, no flag and no migration.

**Known edges.**

- A copy and a rollback can still hold a stored retired step. The run fails that step, so the agent never runs.
- `routes/agent._load_dynamic_agents` reads through `acb_graph.get_session()`, which binds no tenant. So in a request it reads `agents.json` (`[]`), and the org's own dynamic agents do not reach `known_agent_names()`. On the local stack on 2026-12-01, validate gave `unknown_agent` for a draft that named a `dynamic_agents` row of its own org. This was true before WFC-5. The R8 test binds a tenant on the connection to show the accept rule. The fix is a separate task.
- The words of the chat tool (`_WFA_RETIRED_STEP`) say that the helper "added" the step, also for a stored one.
- The editor calls the Save before Publish and Test. So a refused Save of a draft with a retired step shows the 422 answer as raw JSON in the notice, with the words inside. Production holds no such draft.

## Done when

1. `known_agent_names()` holds no name of `retired_agent_names()`. It holds `orchestrator` and the org's own `dynamic_agents` rows. A dynamic row with a retired name does not add it back. Fences: `test_workflows_catalog_offer.py::test_known_agent_names_holds_no_retired_name` and `test_workflows_retired_agent_r8.py::test_r3_known_agent_names_with_a_tenant_bound` (R8).
2. A Save, a draft run and a publish of a retired step each answer 422 `graph_invalid`. The issue is `retired_agent`, with the exact words and the node id. Fences: `test_a_save_of_a_retired_step_gets_422`, `test_a_draft_run_of_a_retired_step_gets_422` and `test_a_publish_of_a_retired_step_gets_422`. The validate fences are `test_the_validate_route_names_the_retired_step` and `test_a_graph_that_names_a_retired_agent_is_refused`.
3. A stored version with a retired step ends its run `failed`, and the step carries the words. `run_agent` never runs. Fences: `test_the_run_step_refuses_a_retired_assistant`, `test_a_stored_version_with_a_retired_step_fails_that_step` and `test_workflows_retired_agent_r8.py::test_r1_*` (R8, through `_execute_run`).
4. The inspector keeps its "retired" label, and the TS list equals the registry less the offer. Fences: `test_the_inspector_list_of_retired_names_equals_the_registry_less_the_offer` and `test_the_retired_names_are_the_registry_less_the_offer`.
5. The pull request states the R6 counts. Production on 2026-11-30: 2 workflows, 0 versions, no `agent` node. The repository on 2026-12-01: no seeded graph, Studio template or preset names a retired assistant. The dev seeds make no workflow.

## Verify

Run each command under `timeout`. The R8 suite needs a PRIVATE database in `TENANT_LADDER_DATABASE_URL`. The `git grep` finds two lines in `email/automation/drafting.py`. They are the docs of an email consult, not a graph.

```
timeout 900 uv run pytest tests/unit/test_workflows_catalog_offer.py tests/unit/test_workflows_copilot.py tests/unit/test_workflows_node_offer.py tests/unit/test_workflows_engine.py tests/unit/test_studio_workflow_acts.py tests/unit/test_workflows_retired_agent_r8.py -q -rs
git grep -nE '"agent": *"(crm-assistant|projects-assistant|task-manager|email-assistant|whatsapp-assistant|app-builder|apis-config)"' -- apps workbench
```
