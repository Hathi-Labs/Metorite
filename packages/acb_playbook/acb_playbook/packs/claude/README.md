# Claude Code pack

kit_version: 4

This pack makes Claude Code show each sub-agent on the Agents map. It holds no second copy of the rules.

The core is the file `kit/agents-md.md`. `CLAUDE.md` imports it. The folder `kit/skill` holds the detail.

## Install

1. Merge `.claude/settings.json.example` into `.claude/settings.json`.
2. Keep the server name of the hooks equal to the name that you gave the MCP server.
3. Start a new session, claim a task and start a sub-agent.

## What the hooks do

Each hook calls `report_subagent` over the connection of the session. So an OAuth sign-in works, and no hook reads a token.
A failed call never stops the sub-agent.
