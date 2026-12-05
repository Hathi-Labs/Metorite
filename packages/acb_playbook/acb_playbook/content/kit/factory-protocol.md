---
slug: kit/factory-protocol
version: 1
title: Kit: the factory protocol
summary: Five things a session sends so the agent map shows the line of work: the wait, the handoff, the role, the job and the topology.
audience: both
---

# The factory protocol

Send these five things from your session. The agent map then shows who works, who waits and who takes the work next. All five are display data and grant nothing. The coordinator sends each one. A sub-agent never posts.

For the whole session loop, read `kit/team-setup`.

## What to send at each step

A run is the record of your session on one task. `claim_task` gives its id as
`agent_run_id`. Send that id as `run_id` in each later call.

- **While you work.** Post a `thought` at least once a minute, or the map shows your run as idle after 5 minutes.
- **You take a task.** Send your `role` with `claim_task`.
- **You lead a team.** Send `topology` with `set_run_plan`.
- **A check or a test run starts or ends.** Call `report_job`.
- **You start a long wait.** Send `waiting` and name who holds the work.
- **A reviewer gives a verdict.** Send one review record with `report_job`.
- **The work enters the merge queue or a release.** Call `report_job` at each change, while your run is open.
- **You stop.** Send `handoff` and name who takes the work.

The sections below give each field and its values.

## One task, end to end

Each line is one call: the tool name, then its input. Send your own ids. A real session also posts a thought each minute.

```text
claim_task {"task_id": "0a1b2c3d-1111-4222-8333-444455556666", "expected_version": "2026-01-02T10:00:00+00:00", "agent_label": "builder-1", "role": "builder"}
set_run_plan {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "topology": "pipeline", "steps": [{"content": "Build the change", "status": "inProgress"}, {"content": "Review and merge it", "status": "pending"}]}
report_job {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "job_id": "ci-42", "kind": "github_action", "name": "checks", "state": "running"}
post_agent_activity {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "type": "thought", "body": "Waiting for the checks.", "idempotency_key": "wait-ci-42", "waiting": {"on": "ci", "until_minutes": 30, "ref": {"job": "ci-42"}}}
report_job {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "job_id": "ci-42", "kind": "github_action", "name": "checks", "state": "passed"}
post_agent_activity {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "type": "thought", "body": "The checks passed.", "idempotency_key": "ci-42-done"}
report_job {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "job_id": "review-12-r1", "kind": "review", "name": "reviewer", "state": "passed", "verdict": "approve", "round": 1, "pr": "acme/app#12"}
report_job {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "job_id": "queue-12", "kind": "merge_queue", "name": "merge queue", "state": "queued"}
report_job {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "job_id": "queue-12", "kind": "merge_queue", "name": "merge queue", "state": "passed"}
finish_agent_run {"run_id": "9f8e7d6c-1111-4222-8333-444455556666", "idempotency_key": "finish-12", "handoff": {"done": "The change merged.", "left": "Watch the release.", "next": "Report the release job under your run.", "to": {"lane": "release-1"}}}
```

## The wait

Send `waiting` with `post_agent_activity` before a wait of more than 2 minutes. Only an activity of type `thought`, `action` or `response` takes `waiting`.

| Field of `waiting` | Need | Values and limits |
|---|---|---|
| `on` | required | `ci`, `review`, `deploy`, `member`, `agent` |
| `until_minutes` | required | 1 to 120 |
| `note` | optional | at most 200 characters |
| `ref` | optional | object |

`ref` names who holds the work. Send exactly one key.

| Key of `waiting.ref` | Need | Values and limits |
|---|---|---|
| `run_id` | one key | uuid |
| `job` | one key | 1 to 64 characters, only `A-Z a-z 0-9 . _ : -` |
| `member` | one key | 3 to 254 characters |
| `question` | one key | uuid |

- `run_id` is another run of your organization. `get_agent_map` gives its id, where the agent map is on.
- `job` is an open job of this run, so call `report_job` first.
- `member` is the email address of a person who can see the task.
- `question` is the id of an open question on the same task, from another run. Most sessions never send it. `list_agent_runs` gives your runs of a task, and `get_agent_run` gives the activities of one run. The id of an activity of type `elicitation` is the question id.

`agent` means another agent. While your own sub-agents work, send no `waiting`. Post a `thought` each minute.

When your own run asks a question, it already shows that it waits. Send no `waiting` then, because the server accepts the call and stores no wait.

A refused holder gets 422, and nothing changes. A server can set a lower limit for `until_minutes`. It then refuses a longer wait, so send a shorter one.

The next activity or a plan write ends the wait. So during a wait, post no plain line. To keep the wait, send `waiting` again with each line. A run with an open wait does not show as idle before the wait time ends.

## The handoff

`release_task` and `finish_agent_run` take `handoff`.

| Field of `handoff` | Need | Values and limits |
|---|---|---|
| `done` | optional | 1 to 1000 characters |
| `left` | optional | 1 to 1000 characters |
| `evidence` | optional | 1 to 1000 characters |
| `next` | optional | 1 to 1000 characters |
| `to` | optional | object |

A handoff with work left needs a next step. So send `next` with `left`.

`handoff.to` names who takes the work. Send exactly one key.

| Key of `handoff.to` | Need | Values and limits |
|---|---|---|
| `run_id` | one key | uuid |
| `lane` | one key | 1 to 40 characters, no control characters |
| `member` | one key | 3 to 254 characters |

- `run_id` is another run of your organization.
- `lane` is the `agent_label` that another session of your member sends. Metorite checks only its form, so an unknown name draws no line.
- `member` is the email address of a person who can see the task.

A refused taker gets 422. Then there is no release and no finish. The map draws the line to the taker for 24 hours. It reads only the newest handoff note of each task.

## The role

`claim_task` and `start_agent_run` take `role`.

| Field of `claim_task` and `start_agent_run` | Need | Values and limits |
|---|---|---|
| `role` | optional | `orchestrator`, `builder`, `verifier`, `reviewer`, `merger` |

Only an agent sends a role. A new value replaces the old one, and a call with no `role` keeps it. A resume or a reopen of the run clears the role. To set it again, call `start_agent_run` with your `role` and a new `idempotency_key`. A resume or a reopen also clears `agent_label`, so send it in the same call.

## The job

Call `report_job` at each change of state of a job, and never at each poll. A job is a check run, a test run, the merge queue, a release or a review.

| Field of `report_job` | Need | Values and limits |
|---|---|---|
| `run_id` | required | uuid |
| `job_id` | required | 1 to 64 characters, only `A-Z a-z 0-9 . _ : -` |
| `kind` | required | `github_action`, `ci_local`, `merge_queue`, `release`, `review`, `account_switch` |
| `name` | required | 1 to 40 characters, no control characters |
| `state` | required | `queued`, `running`, `passed`, `failed` |
| `link` | optional | 1 to 2048 characters, starts with `https://` |
| `verdict` | optional | `approve`, `changes`, `block` |
| `round` | optional | 1 to 1000 |
| `pr` | optional | 1 to 212 characters, form `owner/repo#N` |
| `box` | optional | 1 to 60 characters, no `@`, no control or format characters |
| `from_account` | optional | 1 to 258 characters, a masked name, form `a***@example.com` |
| `to_account` | optional | 1 to 258 characters, a masked name, form `a***@example.com` |
| `test` | optional | `passed`, `failed`, `not_run` |

- The first report of a job needs an open run that holds the task.
- A report under a run of another connection gets 403.
- A report under a run of another member gets 404.
- A link with a user name or a password gets 422.
- A release or a finish ends each open job of the run, and a later report changes nothing. So report the end of each job before you stop.
- When the merge queue or a release continues after your session stops, the session that takes the work reports it under its own run.
- The server refuses a report from a person.
- A job moves only forward. `passed` and `failed` are final.
- A run holds at most 20 open jobs. One more gets 429.
- Metorite drops the query and the fragment of `link`.
- Where the agent map is off for your organization, `report_job` answers not found.

For a script that reports a job, read `kit/hooks-example`.

### The review record

Send one record for each review verdict. `verdict`, `round` and `pr` come together, only with kind `review` and a state of `passed` or `failed`. `approve` goes with state `passed`. `changes` and `block` go with state `failed`.

- Use a new `job_id` for each verdict. A job that ended never changes.
- The session that dispatches the reviewer sends the record.
- Metorite stores `pr` in lower case.
- A verdict of a verifier is not a review record.

## The topology

When you lead a team, send `topology` with `set_run_plan` on your own run. To pick a value, read `patterns/topologies`.

| Field of `set_run_plan` | Need | Values and limits |
|---|---|---|
| `run_id` | required | uuid |
| `steps` | required | at most 30 steps |
| `topology` | optional | `pipeline`, `router`, `fan_out`, `orchestrator_workers`, `creator_critic`, `hierarchical`, `swarm`, `debate` |

| Field of one step in `steps` | Need | Values and limits |
|---|---|---|
| `content` | required | 1 to 200 characters |
| `status` | required | `pending`, `inProgress`, `completed`, `canceled` |

- `steps` replaces the whole plan, so send every step each time.
- An empty list, `[]`, clears the plan.
- A call with no `topology` keeps the old one.
- A plan write ends a wait, so post the wait after the plan.
