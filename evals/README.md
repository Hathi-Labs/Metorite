# Evals — Metorite harness & skill evaluation (ADR-017, HH-1)

Three complementary layers, from cheapest/most-deterministic to most realistic:

| Layer | What it locks | Needs LLM? | CI |
|---|---|---|---|
| [`trajectories/`](trajectories/) | Harness invariants as golden trajectories: HITL round-trips, stream replay/reconnect semantics, delegation guards, tool-failure recovery, the Workflows engine (compile → run → approval pause → replay-resume) | No | **blocking** (`skill-eval.yml`) |
| [`inspect/scenarios.py`](inspect/scenarios.py) | Skill scenarios scored on the structural contract (citations, JSON shape) via Inspect AI | mockllm smoke in CI; live model locally | blocking (smoke) |
| [`promptfoo.yaml`](promptfoo.yaml) + per-skill `skills/**/evals/cases.yaml` | Golden-case outputs of each skill against a real model | Yes (`LITELLM_BASE_URL`) | opt-in until CI secrets are wired |
| [`coding_engine/`](coding_engine/README.md) | WS-43v. Eight Projects coding tasks on projects-assistant, through the real executor, with a deterministic checker for each task | The sweep: yes, through the Router on a local stack. `--scripted`: no | The checkers and the harness: the unit job. The scripts in the image: `sandbox-docker.yml` |
| [`projects_ops/`](projects_ops/README.md) | WS-46 P3. Seven Projects operations tasks (PO-1 to PO-7) on projects-assistant, through the real executor. Each checker reads the requests that a stub of the Projects API saw, and the cards | The sweep: yes, through the Router on a local stack. `--scripted`: no | `--scripted`, both covers: `skill-eval.yml`. The checkers and their mutations: the unit job |
| [`email_insights/`](email_insights/README.md) | WS-17 EM-T14b-1. 43 synthetic mails for the Insights finance job, and the expected facts of each. The real checks of `insights_extract.py` run on each answer, and four bars score the facts. A scripted run adds a fifth bar, and must be exact | The sweep: yes, and EM-T14b-2 adds it. `--scripted`: no | The scripted run, the bars and their mutations: the unit job |
| [`crm_note_labels/`](crm_note_labels/README.md) | WS-53 CRM-Q26. 18 synthetic CRM notes and the expected kind, action and urgency of each. The real `pack` and `reader` of `crm_sync/note_labels.py` run on each answer, and five bars score the rows. A scripted run must be exact | The sweep: yes, and it is not built yet. `--scripted`: no | The scripted run, the bars and their mutations: the unit job (`test_crm_note_labels.py`) |
| [`team_chat_insights/`](team_chat_insights/README.md) | WS-WA TC-5a. One invented work group in Hindi and English, with the items that the model must find and must not find. The real prompt and checks of `insight_prompt.py` run, and four bars score the answer | The sweep: yes, and it is not built yet. `--scripted`: no | The scripted run and its bars: the unit job (`test_team_chats_insights.py`) |
| [`crm_mapping/`](crm_mapping/README.md) | WS-53 CRM-Q20-1. Three synthetic CRM schemas, one in the shape of DEWiN, with the expected role, targets and stage map of each. The real `Pipeline` of `crm_sync/map_pipeline.py` runs on each, and seven bars score the items, the requests, the cost and a second run on the cache. A scripted run must be exact | The sweep: yes, and it is not built yet. `--scripted`: no | The scripted run, the bars and their mutations: the unit job (`test_crm_map_pipeline.py`) |
| [`crm_founder_questions/`](crm_founder_questions/README.md) | WS-53 CRM-Q30. 31 founder questions over a seeded synthetic CRM in the shape of DEWiN. Plain Python computes each fact. The real tools of `crm_tools.py` run each call, and nine bars score the calls, a line and the figures of the tool output, the numbers, the chat check of CRM-Q29, the names, a flag, a forbidden number and the agreement with the route. A scripted run must be exact | `--scripted`: no. `--live`: yes, a manual run on a local stack | `--scripted` and its mutations: the unit job (`test_crm_founder_questions.py`). The route agreement: the R8 job (`test_crm_founder_questions_r8.py`) |
| [`search_company/`](search_company/README.md) | WS-KG KG-1. 50 synthetic questions (10 each for email, CRM, tasks, Knowledge and people) asked of `GET /search/company`, and the gold id of each from the seed. It scores recall at 5, p50 and p95 latency, the empty sources and the skipped sources. `--live` asks a gateway on this machine with a real set that stays off the repo | `--fixture`: no, and no embedding call. `--live`: no | `--check`: `skill-eval.yml`. The score maths, `--live` against a fake server and the route on a real database: the unit job and the R8 job (`test_search_company_eval.py`, `test_search_company_eval_r8.py`) |
| [`email_narrowing/`](email_narrowing/README.md) | WS-48 N2. Five questions of email-assistant on 300 synthetic mails, each one two ways: today's path and `narrow_and_read`. It records tokens and credits on each tier. It passes on recall 100 percent and a cost of at most 40 percent. Q5 is the expected miss of the lexical search | `--scripted`: no. `--compare`: the real decide door on this machine | `--scripted`: `skill-eval.yml`. The pass rule and its mutations: the unit job |
| [`whatsapp_narrowing/`](whatsapp_narrowing/README.md) | WS-48 N4. Five questions of whatsapp-assistant on 410 synthetic messages, each one two ways: today's path and `narrow_and_read`. It records tokens and credits on each tier. It passes on recall 100 percent and a cost of at most today's path. It does NOT meet the email bar of 40 percent, and it prints that. Q5 is the expected miss of the lexical search | `--scripted`: no. `--compare`: the real decide door on this machine | `--scripted`: `skill-eval.yml`. The pass rule and its mutations: the unit job |
| [`agent_voice/`](agent_voice/README.md) | WS-52 S1. Thirteen cases over the six surfaces of the house voice (chat, title, description, email, message, summary). `acb_llm.voice.voice_lint` scores each answer, by rule. `--live` asks each case with and without the voice and writes the baseline | `--scripted`: no. `--live`: yes, a manual run | `--scripted`: the unit job (`test_agent_voice_eval.py`) |
| [`orchestrator_cos/`](orchestrator_cos/README.md) | WS-52 §11. Fifteen member turns for the orchestrator's chief-of-staff role: status, attention, decisions, relays, facts, requests for detail, tool names, «» marks and one ask. Eleven deterministic checks score each reply (`bluf`, `length`, `no_dump`, `no_relay`, `recommendation`, `mentions`, `keeps_deliverable`, `voice`, `no_tool_name`, `no_guillemets`, `one_ask`), and an optional model judge adds a rubric. `--live --arm` records a before arm and an after arm | `--scripted`: no. `--live`: yes, a manual run through the Router | `--scripted`: the unit job (`test_orchestrator_cos_eval.py`) |
| [`one_assistant_measure/`](one_assistant_measure/README.md) | WS-67 OA-5. 13 email chats (18 turns) through the real orchestrator run, two ways: delegation to the email assistant, and an eval-only email tool pack. Machine checks score each turn. A tap on the wire records the model calls, the tokens, the time and the cost | `--scripted`: no. `--live`: yes, a manual run through the Router | `--scripted` on both arms, and the checker mutations: the unit job (`test_one_assistant_measure.py`) |
| [`email_to_projects/`](email_to_projects/README.md) | Task 2976. Five chats of the one assistant that turn mail into Projects work: update every status, add a project, "check again", a refused update, a name with no mail. A synthetic mailbox and the real company search formatter. Five checkers read the calls, the cards and the answer | `--scripted`: no. `--live`: yes, off by default, with `--budget-usd`, and it needs an owner OK | `--scripted` and the checker mutations: the unit job (`test_email_to_projects_eval.py`) |
| [`routing/`](routing/README.md) | NS-6 slice 6d. 27 member questions for the one assistant, each with the specialist that must answer it, or none. The catalog checks read the real registry and the real orchestrator. A script drives one case of each answer through the real `orchestrator` run. `--live` asks the real model and writes the baseline | `--scripted`: no. `--live`: yes, a manual run | `--scripted`: `skill-eval.yml`. The checks and their mutations: the unit job (`test_routing_eval.py`) |
| [`image_need/`](image_need/README.md) | WS-VOX VOX-5. 12 member questions with one attached image. `analyze_image` must run exactly once when the answer needs the image, and never when a tool moves the file by its name. The real orchestrator run, tool list and upload note. `--live` asks the real model | `--scripted`: no. `--live`: yes, a manual run with a USD 0.50 cap | `--scripted`: `skill-eval.yml`. The scorer and its mutations: the unit job (`test_image_need_eval.py`) |
| [`books_first/`](books_first/README.md) | Task 5533. Six member questions about orders and payments, with Zoho Books and a mailbox both attached. An `api_read` of `zoho_books` with the right op, name filter and date range must come before any mail tool. The real orchestrator run, tool list and "Connected systems" block. `--live` asks the real model | `--scripted`: no. `--live`: yes, a manual run with a USD 0.50 cap | `--scripted`: `skill-eval.yml`. The scorer and its mutations: the unit job (`test_books_first_eval.py`) |
| [`project_rules_proposer/`](project_rules_proposer/README.md) | WS-ALN ALN-5b. Six synthetic pages for the rule proposer, with a scripted answer for each. The real prompt, call shape, `judge` and `fit` run on each answer, and six bars score the run. `--live` reads pages of the repo and writes the proposals for a lead to mark. `--score` gives the share that the lead accepted | `--scripted`: no. `--live`: yes, through the Router, under a budget of USD 0.50 | `--scripted` and the checker mutations: the unit job (`test_project_rules_static.py`) |
| [`triage_verdict/`](triage_verdict/README.md) | WS-SF SF-3. 32 synthetic intake items, each with SF-2 candidates, a scripted decide answer and a label. The real `triage_verdict` runs on each, and six bars score the run. The duplicate answer must be right in 80% of the cases or more | `--scripted`: no. `--live`: yes, the decide tier through the Router, under a budget of USD 0.50. Without a model it prints SKIP | `--scripted` and the checker mutations: the unit job (`test_triage_verdict.py`) |
| [`studio_builds/`](studio_builds/README.md) | Task 6522 (STU-EVAL). Mira builds the example apps of `briefs.json` in the local Studio, in a real browser, with a robot member. The review captures, the preview rows, the frozen regex checks and the spend of each build. A reviewer who did not build scores each app with `RUBRIC.md` | Yes: the model router of a local stack (`dev_up.sh --model`), with the owner's budget line. `run.sh` stops at `--budget-usd` | The briefs, the frozen checks and the spend count: the unit job (`test_studio_builds_eval.py`) |

## Golden workflow fixtures (`trajectories/workflows/*.json`)

A corpus of whole workflows paired with their expected outcome, executed by one
generic runner (`test_workflow_fixtures.py`). The pattern is n8n's: **adding
coverage is adding a JSON file**, not writing a test.

Each fixture carries its own catalog (agents, module source), its stubs (what
each agent/tool returns), the edit-model graph, the trigger payload, and an
`expect` block. Two shapes:

- `"expect": {"publishable": false, "issues": ["tool_args"]}` — compiling MUST
  fail with those issue codes. These pin the publish gates.
- otherwise — run status, per-node status/output, yielded outputs, and **which
  seams were crossed** (`agent_calls`, `tool_calls`, `tool_args`). That last
  part is the point: a workflow that reports "succeeded" while never calling
  the integration is exactly what a shallower assertion would miss.

Tool argument schemas and destructive-action names come from the **real**
registry, not the fixture — so a fixture breaks when the shipped catalog
changes, which is the early warning you want.

## Layout

```
evals/
  _runner.py            shared promptfoo provider (SKILL.md prompt + fixtures + LiteLLM call)
  promptfoo.yaml        top-level curated golden set (what CI invokes)
  fixtures/entities.json  entity records standing in for graph.read.* results in CI
  inspect/scenarios.py  Inspect AI tasks
  trajectories/         offline pytest golden trajectories (no network, no DB)
  coding_engine/        WS-43v: the Projects coding tasks, their checkers and the runner
  projects_ops/         WS-46 P3: the Projects operations tasks, a stub with write routes, the runner
  email_insights/       WS-17 EM-T14b-1: the synthetic mails of Insights, the scripted answers, the runner
  crm_note_labels/      WS-53 CRM-Q26: the synthetic CRM notes, the scripted answers, the runner
  team_chat_insights/   WS-WA TC-5a: the invented work group, the scripted answer, the runner
  crm_mapping/          WS-53 CRM-Q20-1: the synthetic CRM schemas, the scripted answers, the runner
  crm_founder_questions/ WS-53 CRM-Q30: the synthetic CRM, the founder questions, the recorded routes, the runner
  search_company/       WS-KG KG-1: the synthetic set, the seed, the scorer, the runner (`--check`, `--fixture`, `--live`)
  email_narrowing/      WS-48 N2: the synthetic mailbox, the two paths, the cost measure, the runner
  whatsapp_narrowing/   WS-48 N4: the synthetic chats, the two paths, the cost measure, the runner
  agent_voice/          WS-52 S1: the thirteen voice cases, the scripted answers, the runner
  orchestrator_cos/     WS-52 §11: the fifteen chief-of-staff cases, the scripted answers, the runner
  one_assistant_measure/ WS-67 OA-5: the email chats, the eval-only tool pack, the checks, the runner
  email_to_projects/    Task 2976: mail to Projects chats, the synthetic mailbox, the checkers, the runner
  routing/              NS-6 6d: the routing questions, the harness of many agents, the runner
  image_need/           WS-VOX VOX-5: the image questions, the harness with the image flag, the scorer, the runner
  books_first/          Task 5533: the order questions, the harness with Zoho Books and mail, the scorer, the runner
  project_rules_proposer/ WS-ALN ALN-5b: the synthetic pages, the scripted answers, the checks, the runner
  triage_verdict/         WS-SF SF-3: the synthetic items, the scripted answers, the checks, the runner
  studio_builds/          Task 6522: the briefs, the robot member, the captures, the spend count, the rubric
```

## Running locally

```bash
# Harness trajectories (fast, offline)
uv run pytest evals/trajectories/ -v

# Inspect smoke (offline) / live
uv run inspect eval evals/inspect/scenarios.py --model mockllm/model --limit 1
uv run inspect eval evals/inspect/scenarios.py --model openai/tier-fast -M base_url=$LITELLM_BASE_URL/v1

# Promptfoo golden cases (needs a reachable LiteLLM endpoint)
npx promptfoo@latest eval --config evals/promptfoo.yaml
npx promptfoo@latest eval --config skills/triage/email_classify/evals/cases.yaml
```

## Conventions

- **One golden case per behaviour**, not per prompt-wording — cases assert the
  contract downstream code depends on (citation tokens, JSON keys, bounds),
  not exact strings.
- **Fixtures over DB**: cases reference stable UUIDs; `fixtures/entities.json`
  supplies the entity data so CI needs no graph database. Add fixture records
  when adding cases.
- **Trajectory tests live here, not in `tests/unit/`**, when they lock a
  cross-component agent-visible behaviour (tool → event → user → tool-result)
  rather than a single helper. Unit conventions still apply (no network/DB,
  `asyncio_mode=auto`).
- No `agents.py` / `SKILL.md` change should merge without a passing golden
  case (project plan §9 Quality Gates).
