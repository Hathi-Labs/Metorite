# The eval of what happened in a team chat (TC-5a)

This folder holds one invented work group, in Hindi and English. The owning spec
is `project-docs/specs/team_chats.md`, §6.2 and §7.6.

**Status.** Built on 2026-12-11. The scripted run passes each bar. The model
sweep is not built yet, so no model was measured.

## What it proves

The job shows a model the new messages of a group, and the code checks the
answer. The eval runs the real prompt and the real checks of
`apps/services/gateway/gateway/team_channels/insight_prompt.py`.

| File | What it holds |
|---|---|
| `group.json` | The messages, the items that the model must find, and the messages that must give none |
| `scripted_answer.json` | An answer that an agent wrote by hand. Two items are bad on purpose |
| `run.py` | The runner and the four bars |

Each name, place and message is made up.

## How to run it

```bash
uv run python -m evals.team_chat_insights.run --scripted
```

Exit code 0 means that each bar passed. `tests/unit/test_team_chats_insights.py`
runs the set, and it proves that each bar fails on a run that breaks it.
