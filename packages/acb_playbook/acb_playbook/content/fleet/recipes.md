---
slug: fleet/recipes
version: 1
title: Run a team in your coding tool
summary: How to start each of the eight topologies in Claude Code, Codex and Antigravity, how each member reports, and how the verifier stays independent.
audience: both
---

# Run a team in your coding tool

This page tells you how to run each topology of `patterns/topologies` in your coding tool. Read the shared steps first. Then read the section of your topology, and the line for the tool that you run in.

## The defaults

- Start with one agent. Add a member only for a bottleneck that you can name and measure.
- For code, the default team is `creator_critic`, also named maker-checker. One agent builds, and a second agent checks the work.
- The agent that verifies is never the agent that built.

## What each tool can do

This table holds only facts with a source. "Not checked" does not mean "no". It means that this page has no source yet. In that case, use the session form.

| Tool | Rules file and connection | Sub-agents in one session | Source and date checked |
|---|---|---|---|
| Claude Code | It reads `CLAUDE.md`, and `AGENTS.md` when no `CLAUDE.md` exists. It connects to the server over MCP. | Yes. A plugin can hold sub-agent files in its `agents/` folder. | https://code.claude.com/docs/en/memory and https://code.claude.com/docs/en/plugins-reference, checked 2026-11-11 |
| Codex | It reads `AGENTS.md`. It connects through a server entry in its config file. | Not checked | https://developers.openai.com/codex/guides/agents-md and https://developers.openai.com/codex/mcp, checked 2026-11-11 |
| Antigravity | It reads `AGENTS.md` or `GEMINI.md`, and skills. It connects through its MCP config file. | Not checked | https://antigravity.google/docs/rules and https://antigravity.google/docs/mcp, checked 2026-11-11 |

## Two forms of a team

**The sub-agent form.** One session holds the task and its run. It starts each member as a sub-agent. A sub-agent holds no task and no claim, and it never posts. Use this form only where the table says yes.

**The session form.** Each member is its own session, with its own task. A person starts each session. This form works in every tool, so it is the safe form. If your tool can run from a script, a script that a person controls can start the session.

## Shared steps

### Start the team

1. The coordinator claims the parent task with `claim_task`.
2. It calls `set_run_plan` with `topology` and one step for each member.
3. In the session form, it makes one task for each member with `create_task` and `parent_task_id`.
4. Before each hand-off, it calls `dispatch_task` for the task of that member. If the answer is not found, go on.
5. It gives each member a brief: the objective, the deliverable, the done-when and the boundaries.
6. It sets a limit for each member and a stop rule for each loop.

### How each member reports

- Each session that holds a task sends `role` with `claim_task`. The values are `orchestrator`, `builder`, `verifier`, `reviewer` and `merger`.
- A member session that gets a hand-off sends `dispatched_by` with `claim_task`. The value is the run id of the coordinator.
- Only a coordinator sends `topology`, with `set_run_plan`.
- The coordinator calls `report_subagent` when each sub-agent starts and when it stops. A hook of the coordinator session can make the call. Where the call answers not found, go on without it.
- A sub-agent never posts. The coordinator posts for it, at least once a minute while it works.
- A member session posts on its own run. It ends with one disposition.

### How the verifier stays independent

- The verifier did not build the change.
- It starts with a fresh context: a new sub-agent or a new session.
- It reads the change from the files, not from the summary of the builder.
- It runs the checks itself.
- It does not edit the change. It reports pass or fail, with the evidence.

### A verifier in its own session

Only one AI session may hold a task. A second session that calls `claim_task` on the task of the builder can get a 409 answer, and it must not try again. Do not count on that refusal. Two terminals on one connection can share one name, and then the claim returns the run of the builder. So a verifier never claims the task of the builder. Use one of these two ways.

1. **A sub-agent under the run of the builder.** The verifier holds no claim. The builder reports it with `report_subagent`, and posts its verdict.
2. **A session with its own check task.** The builder or the coordinator makes a check task with `create_task` and `parent_task_id`. The verifier session claims that task with `role` set to `verifier`. It writes its verdict on the check task, and ends with one disposition.

### Background sessions

A background session runs while no person watches it. Give it one name, one task and a deadline for each wait. A person starts it, or a script that a person controls. Stop it when its task ends.

## The recipes

Each section names the members and the check. Then it gives one line for each tool. Each line uses the two forms and the shared steps above.

### `pipeline`

**Members.** A builder, then a verifier, then a reviewer, in a fixed order. A stage passes only when its check passes.

**Check.** The verifier stage follows the rules of the independent verifier.

- **Claude Code:** The builder session holds the task. After the build, it starts the verifier as a sub-agent. Then it starts the reviewer as a sub-agent.
- **Codex:** Use the session form. Each stage is a session with its own task. A stage hands off with `finish_agent_run`. A person starts the next stage.
- **Antigravity:** Use the session form, as for Codex. A person starts each stage.

### `router`

**Members.** A coordinator that sorts the input, and one specialist for each class. The coordinator writes the class and the reason before it hands off.

**Check.** If the specialist changes code, add a verifier as in `creator_critic`.

- **Claude Code:** The coordinator holds the task. It starts the one specialist as a sub-agent, with a brief for that class.
- **Codex:** Use the session form. The coordinator makes a task for the specialist and records the hand-off. A person starts the specialist session.
- **Antigravity:** Use the session form, as for Codex. A person starts the specialist session.

### `fan_out`

**Members.** A coordinator, and one worker for each independent slice. The slices share no files. The coordinator joins the results.

**Check.** After the join, an independent verifier checks the joined result.

- **Claude Code:** The coordinator holds the task. It starts one sub-agent for each slice, each in its own worktree. After the join, it starts a verifier sub-agent.
- **Codex:** Use the session form. Each slice is a task with its own session and worktree. After the join, a verifier session takes a check task.
- **Antigravity:** Use the session form, as for Codex. A person starts each slice session and the verifier session.

### `orchestrator_workers`

**Members.** A coordinator that finds the split while it works, and the workers that it briefs.

**Check.** Each worker that changes code gets an independent verifier, or one verifier checks the whole result.

- **Claude Code:** The coordinator holds the task. It starts a sub-agent for each piece of work when it finds that piece. It sends the new plan with `set_run_plan` each time.
- **Codex:** Use the session form. The coordinator makes a task for each piece with `create_task` when it finds that piece. A person starts a session for each new task.
- **Antigravity:** Use the session form, as for Codex. A person starts a session for each new task.

### `creator_critic`

**Members.** A creator that builds, and a critic that checks against written criteria. This is the default team for code. Stop after a fixed number of rounds, such as three. Then ask a person.

**Check.** The critic is the independent verifier. Each round uses a new critic with a fresh context.

- **Claude Code:** The builder session holds the task. After each round, it starts a new verifier sub-agent. The verifier reports pass or fail, and the builder repairs a fail.
- **Codex:** Use the session form. The builder holds the task. The critic is a second session with its own check task. The builder reads the verdict with `get_task_context` on the check task.
- **Antigravity:** Use the session form, as for Codex. A person starts each critic session.

### `debate`

**Members.** Two sides with opposite briefs, and a judge with written criteria. The coordinator or a person is the judge. Stop after a fixed number of rounds.

**Check.** The judge reads each case from its record, not from a summary of the other side.

- **Claude Code:** The coordinator holds the task and judges. It starts one sub-agent for each side, each with a fresh context.
- **Codex:** Use the session form. Each side is a session with its own task, and writes its case on that task. The judge reads both cases with `get_task_context`.
- **Antigravity:** Use the session form, as for Codex. A person starts each side.

### `hierarchical`

**Members.** A top coordinator, one coordinator for each part, and their workers. Keep the levels few.

**Check.** Each part gets its own independent verifier before the top coordinator joins the parts.

- **Claude Code:** Each coordinator is its own session with its own task, and sends its own `topology`. It runs its workers as sub-agents. A sub-agent that starts sub-agents is not checked, so do not depend on one.
- **Codex:** Use the session form at every level. Each coordinator holds its own task and sends its own `topology`.
- **Antigravity:** Use the session form at every level, as for Codex. A person starts each session.

### `swarm`

**Members.** Peers that hand work to each other, with no single owner. Use it rarely. A person owns the result.

**Check.** Before the person accepts the result, an independent verifier checks it.

- **Claude Code:** Use the session form, not sub-agents, so that each peer holds its own run. A peer hands off with `release_task` and a note. The next peer claims the task.
- **Codex:** Use the session form. A peer hands off with `release_task` and a note. A person starts the next peer.
- **Antigravity:** Use the session form, as for Codex. A person starts each peer.

## Check yourself

- Did you name the bottleneck, and the measure that proves the gain?
- Does each session that holds a task send its `role`?
- Did the verifier start fresh, read the files and leave the change as it was?
