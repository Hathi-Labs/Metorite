---
slug: foreman
version: 1
title: Lead with the Foreman
summary: When to start one agent or many on your own PC with the Foreman, the commands, one task for each agent, and a verifier that is another agent.
audience: agent
---

# Lead with the Foreman

The Foreman is a small program on one PC. It starts other coding agents as jobs. You lead them. You do not do their work.

**Use it when** you have two or more tasks that touch different files, and the PC has the Foreman. Run `foreman agents` to check. It lists each agent that it found.

## One agent or many

- Start ONE agent when the work is one task, or when the tasks share files. One agent has less to coordinate.
- Start MANY agents when each task is independent. Two tasks in two apps are a good fit. Two tasks in one file are not.
- If you cannot name the gain of a second agent, start one.
- The Foreman runs at most 4 jobs at once. Start no more than it allows.

## The commands

Each command accepts `--json`.

| Command | Use |
|---|---|
| `foreman agents` | Lists the agents that the PC has. |
| `foreman allow <folder>` | Allows agents to edit files in a folder. A person adds `--commands`. |
| `foreman start --agent <id> --folder <path> --task <n> --job "text"` | Starts one job and returns its id at once. |
| `foreman jobs` | Lists the jobs that run. |
| `foreman read <id> [--tail N]` | Shows the last lines and the result of a job. |
| `foreman wait <id...> [--timeout s]` | Waits until each job ends. |
| `foreman tell <id> <text>` | Sends a follow-up to the same job. |
| `foreman stop <id>` | Ends one job and its processes. |

If a folder is not allowed, ask the person to run `foreman allow`. Do not allow it yourself.

## One task for each agent

1. Give each agent its own task on the board. If a task does not exist, ask the person to make it.
2. Start each job with `--task <n>` and its own task number. Write the same number in the job text.
3. Tell each agent in the job text to call `claim_task` for that task first. Then it reads `get_task_context`.
4. Never give two agents one task. The second claim fails, and the work is lost.
5. Write one brief for each job. Name the task, the deliverable and the done-when.

Example. You have two tasks, 101 and 102. Start two jobs, one for each:

```
foreman start --agent claude --folder <path> --task 101 --job "Claim task 101, then build it."
foreman start --agent claude --folder <path> --task 102 --job "Claim task 102, then build it."
foreman wait <id1> <id2>
```

## A verifier is another agent

The agent that builds a slice never verifies it. Start a second job for the check, with its own brief. Give it the task and the changed branch. Ask it to run the tests and to look for the case where the work is wrong. A builder that checks its own work says yes.

## Lead, then check

1. Start the jobs. Run `foreman wait` for them. Wait with a timeout.
2. Run `foreman read <id>` for each job. Read the result, and do not trust a green summary.
3. Use `foreman tell` for a repair. Use `foreman stop` when a job loops.
4. Report to the person what each job did, and what is left. The person decides what ships.

## Check yourself

- Does each agent have its own task and its own folder or branch?
- Is the verifier a different job from the builder?
- Did you start no more jobs than the work needs?
