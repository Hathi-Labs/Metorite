# J3c

Tier: HIGH

Gate: AGENT-SAFE. **The owner decided on 2026-11-11 (task 1201, the recommended defaults).** The rights to stop are the owner of the thing plus any holder of `studio:publish`. The engine may take one narrow stop check between nodes. The check reads the stop state, and it changes nothing else. A flip of the new flag is OWNER-GATE (`enforcement-flip`).

## Status

**J3c-1: 🔨 BUILT, dark (2026-12-01, task 4845).** The engine check and the resume refusal ship behind `WORKFLOW_STOP_ORGS`, empty at ship. A flip is `enforcement-flip`. Fences: `tests/unit/test_workflow_stop_r8.py` (R8) and the stop cases of `tests/unit/test_workflows_engine.py`. **J3c-2: open** (task 4847).

Verified against `origin/main` `612425002` on 2026-12-01 (audit, task 4845). **Part is built:**

- **The workflow stop.** `POST /api/workflows/{id}/disable` and `/enable` (`routes/workflows/publish.py`) need `workflows:publish`. They set `workflows.status='disabled'` with `disabled_reason` and `disabled_at`. Each start door refuses a disabled workflow (`runs.py`, `hooks.py`, `triggers.py`, `scheduler.py`, `service.py`).
- **The skill pause.** `studio_skills.state` holds `paused`. `PATCH /studio/skills/{id}/state` pauses a skill of its owner. `list_loadable` loads only `published` skills and has no cache, so the next chat turn drops a paused skill.
- **App skills.** J3a drops the skill of a paused package (`packages_store.list_app_skills`).

**Built by J3c-1 (dark):** (a) the runner asks `NodeServices.is_stopped()` before each node that it does not replay. (b) `service.resume_run` reads `workflows.status` and refuses a disabled workflow. With the flag empty, both behave as before.

**Open points of J3c-1 (decide before the flip).** (1) A stop read that fails logs `workflows.stop_check_failed` and answers "not stopped". So the run goes on as with the flag off. (2) The flag is read once, when a run starts or resumes. A run that started before a flip keeps the old behaviour.

(3) A Test of the draft (`runs.run_workflow` with `draft: true`) never gets the check, so an author can test a fix before the enable. The run row does not record the draft. So when that Test pauses at a gate, `resume_run` refuses it on a disabled workflow. (4) A gate that paused in an earlier pass keeps `waiting` in `node_results` when a later pass stops the run.

**Not built:** (c) No admin path exists: a holder of `studio:publish` cannot stop the workflow or skill of another member. (d) A stop writes no `app_audit` row.

## What

**The stop of a workflow and of a skill** (§9 item 7). J3c reuses `workflows.status='disabled'` and `studio_skills.state='paused'`. It adds no stop column, so it needs no migration.

**Decisions (dispatcher, 2026-12-01).**

1. **The engine check.** The engine calls one injected `NodeServices` callable, `is_stopped()`, at the top of each node run. The call comes after the replay branch and before the gate. It reads `workflows.status` for the org of the run, fresh for each node, and writes nothing. On a stop, the engine raises a stop. The service, not the engine, closes the run as `cancelled` with the reason `workflow_stopped`. "No new step" means that no new node starts. In a fan-out, MAF cancels a sibling node of the same superstep that already runs, and that node reads `skipped`.
2. **The resume.** `resume_run` refuses a run whose workflow is disabled. It closes the run as `cancelled` and its pause as `rejected`, and it starts no executor. The refusal settles the pause, so the wait scan and the decided scan do not try it again.
3. **A stop is not a failure.** A `cancelled` run does not count toward auto-disable.
4. **The flag.** `WORKFLOW_STOP_ORGS` (a `*_ORGS` flag, empty at ship) gates the engine check and the resume refusal. Today a disable leaves a running run alone, so this changes behaviour.
5. **A skill step.** A skill has no steps. "The skill runs no new step" means that the next chat turn loads no stopped skill. That is true today. J3c adds no check on each tool call.
6. **The rights.** `/disable` and `/enable` also accept the owner of the workflow or a holder of `studio:publish`. `workflows:publish` still works. A store function pauses a skill and takes a `can_publish` argument, on the pattern of `unshare`. So a holder of `studio:publish` pauses the skill of another member. Each stop and each start writes one `app_audit` row: `workflow.disable`, `workflow.enable`, `skill.pause` and `skill.resume`.
7. **The chat twin is deferred.** J3a deferred its chat tool too. The parity row records the deferral.

The engine rule ("the engine does not change") is in `ai_studio.md` §10. `workflows_app.md` §10 holds the ADR-028 reconciliation. The pull request of J3c-1 records the exception in both.

**Non-goals.** A new stop column. A check on each tool call of a skill pack. The pause route of a package (J3a). The credit cap (J3b-2).

## Slices

- **J3c-1 — the engine check and the resume refusal (HIGH, task 4845).** Decisions 1 to 4. Files: `routes/workflows/engine/runner.py`, `engine/handlers.py` (`NodeServices`), `routes/workflows/service.py` (`build_node_services`, `_execute_run`, `resume_run`), the flag reader, `workflows_app.md` §10, `ai_studio.md` §10.
- **J3c-2 — the admin rights, the skill pause and the audit (HIGH, task 4847, after J3c-1).** Decisions 6 and 7. Files: `routes/workflows/publish.py`, `studio/skills_store.py`, `routes/studio/skills.py`, `chat_parity.py`.

## Done when

- **J3c-1.** With the org in `WORKFLOW_STOP_ORGS`: after a disable, the next node of a running run does not start, and the run ends `cancelled` with `workflow_stopped`. A resume of a paused run of a disabled workflow starts nothing and settles the pause. The check writes nothing. A stopped run does not count toward auto-disable. With the org out of the flag, a running run behaves as today. Fan-out branches leave no node as `pending`. Org B cannot see or stop a run of org A. `evals/trajectories/test_workflow_engine_trajectory.py` stays green. Tests: a new `tests/unit/test_workflow_stop_r8.py` and a hermetic case in the engine tests.
- **J3c-2.** A holder of `studio:publish` disables the workflow and pauses the skill of another member, and the next turn does not load that skill. A member with neither right gets 403. Each stop writes one `app_audit` row. Org B cannot stop a workflow or skill of org A. Tests: `test_workflows_lifecycle_rls_r8.py` and `test_studio_skills_routes_r8.py` gain the cases.

**Traps.** MAF runs fan-out branches in parallel. `_mark_unrun` treats every run that is not paused as `skipped`. The trajectory eval locks the engine behaviour and blocks CI.

**Verify with:**

```text
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_workflow_stop_r8.py tests/unit/test_workflows_lifecycle_rls_r8.py tests/unit/test_studio_skills_routes_r8.py tests/unit/test_studio_package_pause_r8.py -p no:xdist
timeout 600 uv run pytest tests/unit/test_workflows_automation_health.py tests/unit/test_studio_skills_routes.py evals/trajectories/test_workflow_engine_trajectory.py
uv run python scripts/affected_tests.py --run
```

**Rung.** Rung 2 of the Studio ladder (demo task 2893).
