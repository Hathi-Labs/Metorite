# WFC-5

Tier: STD, and HIGH for the run-time part

Gate: AGENT-SAFE. After WFC-1 and WFC-3. The run-time part waits for the owner

## Narrowed by the owner, 2026-11-30 (task 4591)

The owner wrote: "I had earlier seen them in the AI Studio workflows as well. I think you can remove them from there as well." A read-only check of production on 2026-11-30 found 2 workflows, 0 published versions and no `agent` node. No graph names a retired assistant. So the "Upgrade to Ask Mira" action and the run-time wait below are not needed.

**The narrowed slice:**
- A workflow accepts only Ask Mira (`catalog.OFFERED_AGENTS`) and the org's own dynamic agents. `known_agent_names()` holds no name of `RETIRED_AGENT_NAMES`.
- Validate and publish refuse a node that names a retired assistant, with the words "Use Ask Mira: Metorite retired this assistant."
- The run path refuses such a node with a failed step, and never hands it to a specialist.
- The inspector keeps its read-only "retired" label.

Tier HIGH, because of the run path. Fences: a validate test, a publish test, an R8 run test, and a test that `known_agent_names()` holds no retired name. This ends the keep of row J of `one_assistant_context.md` §10.4.

## What

**Retire the legacy agent step (task to file).** Two parts. The STD part: an "Upgrade to Ask Mira" action rewrites the DRAFT node only, and the author then publishes a new version. Publish refuses a NEW legacy node. A published version is never rewritten. The mapping: `crm-assistant` to the `crm-records` pack, `projects-assistant` and `task-manager` to the Projects packs, `email-assistant` to the email pack, `orchestrator` to no pack. `apis-config`, `app-builder` and `whatsapp-assistant` have no match. The HIGH part: the run fails closed on a retired agent, with the words "This step used an assistant that Metorite retired. Replace it with Ask Mira." The run-time retirement needs the owner's OK

## Done when

A draft upgrade keeps the other nodes and edges. A published run of a mapped agent is unchanged until the owner confirms the run-time part
