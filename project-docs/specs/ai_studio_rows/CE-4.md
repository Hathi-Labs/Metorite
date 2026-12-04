# CE-4

Tier: HIGH

Gate: AGENT-SAFE. After CE-3. Dark until SBX-9 (D127.2). Task 4793. Joins B5

## What

**A member module runs as a catalog action** (§3.7 layer 3, §6.6.2). The catalog serves a module of a published package as an action. The run goes through `run_tool` in the `tools` container, with no network but the door. The door holds each write for the member's card (§3.7, amended 2026-11-27)

## Done when

A button of a test app runs a module, and its proposed writes wait on one card. A version with code reaches nobody but its author before a holder of `studio:publish` approves it (§19.10 rule 7). The run reads as the viewer (§19.10 rule 8). Fence: `tests/unit/test_studio_module_action_r8.py`

## The split (audit of 2026-12-04, task 4793)

The audit gave NO-GO for the row as one slice. Most parts of the run do not exist on main yet:

- `run_tool` (`user_tool_build.py`) needs a chat turn, and it runs only a tool version. An app button has no chat turn.
- `approve_version` and `request_org_approval` (`packages_store.py`) refuse a version that holds a module.
- The fence of §19.10 rule 7, `tests/unit/test_studio_code_approval_r8.py`, does not exist.
- `sandbox_held` shows a card only in a chat.
- SBX-9 (task 3808) is an owner gate, and it is not done.

So the row splits into five slices. Each slice is HIGH, dark and AGENT-SAFE on a dev stack. Each one waits for the slice above it.

| Slice | Task | What | Needs |
|---|---|---|---|
| CE-4a | 5044 | Approve with code (§19.10 rule 7). A holder of `studio:publish` approves a module version. Before that, only its author reaches it. A module still runs nowhere. Fence: `tests/unit/test_studio_code_approval_r8.py` | CE-3 (merged) |
| CE-4b | 5045 | The catalog lists `module:<package>.<name>` for each module of an approved version, behind a new flag that is off. Nothing runs the row. R8 test | CE-4a |
| CE-4c | 5046 | A run entry with no chat turn, beside `run_tool` and not a copy of it, with a fake broker. The run reads as the viewer (§19.10 rule 8). The writes are held. It also holds the injection guard below. Fence: `tests/unit/test_studio_module_action_r8.py` | CE-4b, a NOTE to gcp-sbx |
| CE-4d | 5047 | The held writes of a module run from an app reach the member's card. An approval runs the approved rows as the member, and a decline writes nothing | CE-4c, the owner decision on the card |
| CE-4e | 5048 | The demo on the dev stack. A button of a test app runs a module, and its writes wait on the card | CE-4d |

Production waits for SBX-9 and the gates SBX-G1, SBX-G6, SBX-G8, SBX-G10, SBX-G11 and WS43-G1 to WS43-G5. BH-3 must be built, not waived (D227.5).

**The injection guard (CE-4c).** A build session reads the catalog through `studio_list_actions` (CE-3b-2). A workflow name in that answer can come from another member of the org. When a module can run, such a name could steer its code.

So in the build session, `studio_list_actions` shows a workflow name only when the member wrote it. For a row that another member wrote, it shows only the id. Fence: a scan in `tests/unit/test_user_tool_build_studio.py`.

The audit chose this guard over two others. A code review before the first run does not help, because §19.3 lets the author run a private version before any approval. A taint mark adds a second card and a new state.

**Drift (audit of 2026-12-04).**

1. "Done when" says "one card". §3.7, as amended on 2026-11-27 (task 3802), says that the door holds each row for the member's card. The gateway then runs each approved row one by one. B4b proposes one batch, all or none. CE-4d waits for the owner to choose.
2. §6.6.1 says that `run_tool` serves both callers. The code binds `run_tool` to a chat turn and to a tool version.
3. §19.10 rule 7 names a fence that is "new with SBX-6". SBX-6a and SBX-6b merged, but the file does not exist.
4. §20.1 and §20.5 use "CE-4" for the Calendar event store. That is a second item with the same id.
