# CE-4

Tier: HIGH

Gate: AGENT-SAFE. After CE-3. Dark until SBX-9 (D127.2). Task 4793. Joins B5

## What

**A member module runs as a catalog action** (§3.7 layer 3, §6.6.2). The catalog serves a module of a published package as an action. The run goes through `run_tool` in the `tools` container, with no network but the door. The door holds each write for the member's card (§3.7, amended 2026-11-27)

## Done when

A button of a test app runs a module, and its proposed writes wait on one card. A version with code reaches nobody but its author before a holder of `studio:publish` approves it (§19.10 rule 7). The run reads as the viewer (§19.10 rule 8). Fence: `tests/unit/test_studio_module_action_r8.py`
