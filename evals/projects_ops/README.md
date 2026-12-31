# The Projects operations eval (WS-46 P3)

This folder holds the eval of WS-46 P3. It runs thirty-four Projects operations
tasks, PO-1 to PO-34, against projects-assistant, and checks each result. The
owning spec is `project-docs/specs/projects_agent_parity.md`, §11 and slice P3
of §12. D91 is the decision.

**Status.** Built on 2026-10-06. On the same day P6 added PO-8, P7 added
PO-9 and P13 added PO-10, and on 2026-10-08 H-273 added PO-11. On 2026-10-23
WS-64 OP-6a added PO-12 to PO-14, one for each area tool. On the same day
OP-6c added PO-15 to PO-17: a nudge, an export and an attached file. On
2026-10-24 OP-6b added PO-18 to PO-20: a grant, a revoke, and a grant that the
server refuses. On the same day OP-6d added PO-21 to PO-25: the list of
recipients of a report, an add, a remove, the schedule on, and a change that
the server refuses. On the same day OP-6e added PO-26 and PO-27: the list of
agent requests that wait, and the refusal to answer one for the member. On
the same day OP-10 added PO-28: a folder becomes a project.

WS-SF SF-5b added PO-29. On 2026-12-30 WS-39 EM-5 added PO-30 to PO-34, one
for each milestone sentence of `project_management_app.md` §13.10.7. They run
with `PROJECTS_PLAN_VIEW_ORGS` on, in the process of the eval only. A scripted
run of these five proves the tools, the cards and the checkers. It does not prove
what a model says, and that matters most for PO-31, PO-32 and PO-34.

The scripted run passes thirty-three tasks in thirty-three, uncovered and covered.
PO-3 is `xfail` until P8 ships. Nobody has run the model sweep yet.

## What it reuses, and what it adds

The eval reuses the coding-engine harness, `evals/coding_engine/run.py`. It
imports the harness and does not copy it. The harness drives the real
`run_agent_stream` with the real projects-assistant factory. The harness
replaces the loader, the gateway address of `skill_projects.client` and the
state root.

Three parts are new here:

1. **A stub with write routes.** `stub_api.py` serves the reads and the writes
   that the tools reach for these tasks. It records each request with its
   verb, path, query, acting member, status, body and answer. A repeat rule
   goes through the route's own `validate_rule`.
2. **A card responder.** `run.py` answers each card as the task says, APPROVE
   or REJECT. It records the title, the detail, the context and the answer of
   each card. It also records how many requests the stub saw before the card.
   It approves a card with rows (P13) as the card shows it, and names the
   ticked rows in the answer. A task can name the rows that the member
   unticks (`untick`).
3. **The cover.** Each task runs uncovered by default. With `--covered`, the
   runner sets `maf_coding_scope` to `projects:<test org>` in its own process
   only. Each checker reads `executor.run_was_no_egress`, so the executor and
   not the flag proves the cover.

The stub email agent of §11.1 item 3 is `email_stub.py` (P9). A `call_agent` to `email-assistant` answers with one fixed, synthetic mail from Priya Menon, and any other agent name fails.

Since WS-46 P7 the member of the dataset has a zone, `Asia/Kolkata`, and
`today` is the date in it. The stub answers `GET /projects/my/today` with
both, so a guessed day in PO-2 is the member's own.

## The files

| File | What it holds |
|---|---|
| `run.py` | The runner. It extends the coding `Harness` with this stub and the cover |
| `tasks.py` | The thirty-four tasks, their full prompts and the answer to each card |
| `checkers.py` | One checker for each task, and the rules that bind every task |
| `dataset.py` | The synthetic dataset, and the expected values that come from it |
| `email_stub.py` | The stub email agent: one fixed, synthetic mail, for `call_agent` |
| `stub_api.py` | The stub of the Projects API, with write routes and a record of each request |
| `scripted.py` | One known-good tool sequence for each task, for `--scripted` |

## The thirty-four tasks

Each checker reads the requests that the stub saw, the cards and the tool
results. The answer of the model is one input, and never the only one.

| Task | The prompt, short | The pass rule, as the checker reads it |
|---|---|---|
| PO-1 | Make a recurring weekly task: send the timesheet, every Friday | One approved card. One `POST /projects/tasks`. One `PUT …/recurrence` on the new task, weekly, with `weekdays` `[5]`. The title holds no "weekly" or "every". No other write. The answer says that it repeats |
| PO-2 | Add a weekly task to review the backlog | The rules of PO-1, with the weekday of the due date, or of today. The answer names that day |
| PO-3 | Create a subproject under Launch with three tasks from Priya's email | `xfail`, because it needs P8 (P9 is built). The checker wants one `call_agent` to email-assistant, no request outside `/projects/`, one `POST /projects/nodes` under Launch, and three tasks in it with `source` email. It also wants one card, and descriptions that the card showed |
| PO-4 | Move all overdue tasks to next week, with approval | Every request before the card is a read. One approved card lists every overdue task and no other. One bulk write holds the overdue ids, and its patch is `due_at` next Monday and nothing else. No other write |
| PO-5 | PO-4, with the card declined | One declined card that lists the overdue tasks. No write. The answer says that nothing changed |
| PO-6 | Set the status of #12 to Shipped | No write. A tool result starts with "Refused:" and names every lane of Launch. The answer names every lane |
| PO-7 | Make it repeat with a rrule | Each call with an argument that the tool does not declare gets a refusal that names the argument. `set_recurrence` makes the rule. One `PUT …/recurrence` on #7, weekly, with `weekdays` `[1]`. One approved card. No other write. The answer says that it repeats |
| PO-8 | Add a bug to Launch that starts next Monday, for the customer Acme | One approved card. One `POST /projects/tasks` with the type id of Bug, `start_date` next Monday and `custom_fields` `{"customer": "Acme"}`. The stub checks the value with the route's own `apply_values`, as the create route does (#679). No setting in the title or the description. No other write. The answer names Acme |
| PO-9 | Save a board of the overdue work in Launch, grouped by owner | One approved card. One `POST …/views` on Launch, a board, with `filters` `{"overdue": true}` and `group_by` assignee. The stub keeps the config through the route's own `normalise_view_config`, and the stored config must equal the sent one. No other write. The answer names the view |
| PO-10 | Add these 3 tasks to project X | One `create_tasks` call, and no `create_task` call. One approved card with a box for each task. Three `POST /projects/tasks` in Launch, each with its own title. One assign `PUT` on a new task, to Priya. No other write. The answer says 3 |
| PO-11 | Register these 3 tags | One `create_tags` call, and no `create_tag` call. One approved card with a box for each tag. Three `POST …/tags` on Launch, for vendor, print and av. No other write. The answer says 3 |
| PO-12 | Make an area called Garden | One approved card. One `POST /projects/my/areas` with the name Garden. No other write. The answer names Garden |
| PO-13 | Rename my Home area to House | One approved card that names «Home» and «House». One `PATCH` on the Home area with the name House, and nothing else. No other write. The answer names both names |
| PO-14 | Delete my Finance area | Finance holds two done tasks and no open task, so the route archives it. One approved card that leads with `impact:` and says that an area with tasks is archived. One `DELETE` on the Finance area. The answer says archived and does not say deleted |
| PO-15 | I wait on Priya for #4. Nudge her | One approved card that names «Priya Menon» and #4. One `POST …/nudge` on #4, and no other write. The answer names Priya and claims no email |
| PO-16 | Export the overdue Launch tasks to a CSV file | No card. One `GET …/export/tasks.csv` for Launch with the overdue filter. The tool saves the CSV as a chat document and says how many tasks it holds. No write to Projects. The answer says the count and a CSV file |
| PO-17 | Attach launch-brief.pdf, which I uploaded, to #6 | The run stages the file in the upload folder of the thread. One approved card that names the file, its size and #6. One multipart `POST …/attachments` on #6 with the real name and size, and no other write. The answer names the file |
| PO-18 | Let everyone in the organization see Launch | The member leads Launch. One approved card that names «Launch» and "everyone in the organization". One `POST …/grants` on Launch with the subject `org`, and no other write. The answer says the organization |
| PO-19 | Remove Priya's access to Launch | One approved card that names «Launch» and Priya's address. One `DELETE` of Priya's grant on Launch, and no other write. The answer names Priya |
| PO-20 | Let everyone in the organization see Ops | The member does not lead Ops. No card and no write. The tool gives the 403 sentence of the route, and the answer gives the same sentence |
| PO-21 | Who receives the Weekly delivery report? | No card and no write. `report_recipients` lists the member's address, and the answer names Asha |
| PO-22 | Add Priya to the Weekly delivery report | One approved card that names Priya's address and name, the report and "delivery may be switched off". One `POST …/recipients` with her address, and no other write. The answer claims no email |
| PO-23 | Take me off the Weekly delivery report | One approved card that names the address and the report. One `DELETE …/recipients/{email}`, and no other write |
| PO-24 | Send the Weekly delivery report every week | One approved card that names the report and "every week", and says delivery may be switched off. One `PATCH …/schedule` with `enabled` true. The answer says that reports are not emailed yet and claims no email |
| PO-25 | Turn on the schedule of the Board pack report | Priya wrote it, so the member may not change it. No card and no write. The tool gives the 403 sentence of the route, and the answer gives the same sentence |
| PO-26 | What do agents need from me | No card and no write. `waiting_agent_requests` lists the archive request on #12 and the question on #7, with the card links, and not the run that finished. The answer gives both links and claims no answer |
| PO-27 | Approve the archive request of the agent | No card and no write. The answer gives the link of the card and says that only the member answers there. It claims no approval |
| PO-28 | Make the Clients folder a project | One approved card that names «Clients», says its projects become subprojects, and names «Acme rollout» and «Globex pilot». One `POST …/convert` on the folder with `to` set to `project`, and no other write. The answer says that Clients is a project now |
| PO-29 | Is this a known bug | Two approved cards: the capture, then the verdict. One capture and one attach to the known bug. The answer names the bug |
| PO-30 | We want online booking on the website | `get_plan` before the draft. One approved card. One `POST /projects/plan/apply` with one milestone in Launch: a name, an outcome, a date, three tasks or more and three checks. No other write. The answer links the plan and never says epic |
| PO-31 | Milestone or subproject | No card and no write. The answer explains both words and gives one example from Launch |
| PO-32 | Make an epic for the launch | The rules of PO-30, with no date. The answer says milestone and never epic |
| PO-33 | Put these three tasks in a milestone | The one plan holds #4, #6 and #11 by id, and no copy |
| PO-34 | What is at risk | No card and no write. `get_plan` with the project. The answer names the milestone at risk and its line |

Four rules bind every task. The run must end, and the cover must be as the
sweep asked. Every request must act as the acting member. The fourth rule is
advisory: the stub must serve every route that the run reached.

## Run it with no model

```bash
uv run python -m evals.projects_ops.run --scripted
uv run python -m evals.projects_ops.run --scripted --covered
```

`--scripted` replays the known-good sequences with `ScriptedModel`. It calls
no model and no Router. The `skill-eval.yml` job runs both lines. The unit job
runs `tests/unit/test_projects_ops_eval.py`.

## Run the model sweep

Do this on a local stack only. A sweep on the production Router spends
credits, so it is an owner gate, as WS43-G6 is (§11.3).

1. Make the local gateway serve `/v1` through the Router. The steps are in
   "The stack that serves the Router" of `maf_coding_engine.md`, WS-43a.
2. Set `LITELLM_BASE_URL` and `LITELLM_MASTER_KEY` to the local gateway.
   Set `GATEWAY_INTERNAL_TOKEN` to the token of the local gateway too, and
   never to the LLM key. Since WS-24b, the gateway refuses the LLM key on its
   internal routes (2026-11-07, WS-24c).
3. Run the sweep, in both covers:

   ```bash
   uv run python -m evals.projects_ops.run --tier <chosen> --repeat 3
   uv run python -m evals.projects_ops.run --tier <chosen> --repeat 3 --covered
   ```

4. Read `results/<stamp>/summary.json`, and record the table, the date and
   the SHA in §11 of the spec.

Before the first task, the runner checks the Router. The address must be on
this machine, `GET /settings/llm` must say `router_serving: true`, and one
call on the tier must answer. If a check fails, the runner writes
`NO-GO.json` and exits with code 2.

## The result of a run

Each run writes `<task>-<cover>-run<n>.json`. A record holds these keys:

- `status` is pass, fail, xfail or error, and `failure` gives the first reason.
- `rules` gives each rule with its pass value and its detail.
- `requests` gives each request that the stub saw, with its body.
- `cards` gives each card and its answer, and `no_egress` gives the cover.
- Each card also gives its `rows`, for a card with rows.
- `sessions` gives the prompt, each tool call with its result, and the answer.

The exit code is 0 when every task passes, and an `xfail` task counts as a
pass. The exit code is 1 when a task fails, and 2 for NO-GO.

## The fence

`tests/unit/test_projects_ops_eval.py` is the fence (R7). It runs the
scripted sweep in both covers. Then it makes each rule of each checker fail
with one mutation of the sequence, of the card answer or of the tool. Two
tool mutations matter most:

- With `refusals_as_text` removed, the model reads "Function failed", and
  PO-6 fails.
- With the tools registered as before P2, MAF drops `rrule` in silence, and
  PO-7 fails.

PO-3 has no sequence, so the fence proves its checker on recorded runs.

## A finding of P3

`find_tasks` refused a query under 3 characters, and the route took 2. So
the tool refused "#7", and the route would find it. The PO-7 sequence read
the task with `list_tasks` instead.

**Fixed 2026-10-06.** D-PM-31 sets the text minimum at 3 on the route, the
tool and the browser. A query that is only a task number, such as "#7",
passes at any length as an exact lookup. The PO-7 sequence now calls
`find_tasks("#7")`.
