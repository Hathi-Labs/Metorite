---
slug: kit/hooks-example
version: 5
title: Kit: hook examples
summary: Small hooks that keep a session on its task.
audience: agent
---

# Kit: hook examples

A hook is a small script that your coding tool runs at a set moment. These examples keep a session on its task. Write each hook so that it never blocks forever and never reads a secret.

## Session start

Print the steps of your routine and the tasks that this member holds. If the service does not answer, print nothing and let the session start.

## Before a pull request is created

Check that the description has a task link, a task id, or a line that says "No task: reason". Warn when it has none.

## Before a push

Warn when the branch name has no task id.

## When a turn ends

Block the end of the turn once when the session holds a task and has no result. Name the four ways to end: review or done, a question, a park on the checks, or a release. A second end passes, so the hook never traps a session.

## When a sub-agent starts or stops

Show each sub-agent under its session on the Agents map. Your tool runs a hook when a sub-agent starts and when it stops. In Claude Code these are the events `SubagentStart` and `SubagentStop`.

In Claude Code, use a hook of type `mcp_tool`. It calls `report_subagent` over the connection of the session. So it works with an OAuth sign-in and with a box token, and it needs no script and no token.

```json
{
  "hooks": {
    "SubagentStart": [
      {
        "hooks": [
          {
            "type": "mcp_tool",
            "server": "metorite",
            "tool": "report_subagent",
            "input": {
              "agent_id": "${agent_id}",
              "agent_type": "${agent_type}",
              "event": "start"
            },
            "timeout": 10,
            "onFailure": "continue"
          }
        ]
      }
    ]
  }
}
```

Add the same block for `SubagentStop`, with the event `stop`. The Claude Code kit ships both in `.claude/settings.json.example`.

With no run id, Metorite uses the newest open run of this session. So the session claims its task before it starts a sub-agent.

A client with no sub-agent events has no hook. There the coordinator calls `report_subagent` itself, with `start` before the sub-agent and `stop` after it.

## When an external job changes state

Show each job that a session waits on under its run on the Agents map. A job is a check run on your code host, a local test run, a merge queue, a release or a review.

1. When the session claims a task, keep the run id that the claim gives. Give it to each job script, for example in the variable `METORITE_RUN_ID`.
2. Wrap the command that starts or watches the job. Before the command, call `report_job` with `queued` or `running`. Send the run id, a job id, the kind, a name and the state.
3. After the command, call `report_job` again with the same job id and `passed` or `failed`. Send the link of the job when you know it.
4. Use one job id for one thing, such as the kind, the change number and the commit. A second report of that id moves the same job.
5. With no run id, report nothing. Never take the newest run as a guess.
6. Report with a short time limit. A failed report never changes the output or the exit code of the wrapped command.

A job that a service ends, such as a merge queue, ends under the same run when the service reads the run id from the queue entry.

## Rules for every hook

- Read only files and the tool result. Never read a sign-in token.
- Use a short time limit. Pass when the hook cannot decide.
- Keep a test for each hook.
