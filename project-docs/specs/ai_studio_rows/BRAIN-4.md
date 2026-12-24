# BRAIN-4

Tier: HIGH

Gate: AGENT-SAFE. One PR for each act. The flips are OWNER-GATE

Task: 6536. Act 1 is task 6662.

## What

**Chat parity for the last acts.** The Studio screen can do each act, and the chat cannot. This row holds two acts. Each act has its own PR.

| Act | Slice | State |
|---|---|---|
| 1. The saved versions of a draft: list and restore | BRAIN-4a, task 6662 | 🔨 BUILT, dark (2026-12-23) |
| The repairs of act 1 before its flip | BRAIN-4b, task 6706 | 🔨 BUILT, dark (2026-12-23) |
| 2. The run-as consent | BRAIN-4c | open, next |

### Act 1, the saved versions

A member asks "which versions of my claims app do I have?" and "put back the version of yesterday".

1. **One tool.** `studio_revisions` in `studio_tools.py` has the acts `list` and `revert`. It calls the G17 routes as the member, and no route changes.
2. **The pack.** It is the one tool of the dark pack `studio-history`, before `studio-share`. The pack has no surface and is not in `FOLLOWS`. A Studio turn is at its cap of 110 tools.
3. **The list.** One page holds at most 25 versions, newest first, in one untrusted frame. A page that leaves versions out gives `next_before` and the count of the rest. A time is in UTC.
4. **The card.** A restore always shows one card, in a clear chat too. The tool reads the version, the draft and the draft files first. The card names the app, the version, its date and each part that changes, with the file names. It shows at most 12 parts and 12 files, and a line counts the rest.
5. **The write.** Only `approved` sends the POST, with `based_on` and `files_based_on` of that read. So a save behind the card gives 409 `draft_changed`, and nothing changes. One change is not seen: a change of the pictures alone, because `manifest_hash` leaves `assets` out. The history keeps the old picture map, so no picture is lost. An answer of 500 or more says that the restore may have worked.
6. **The refusals.** The answer carries the text of the server. Each 404 reads the same. So another member, another organization and a closed flag learn nothing about the app.
7. **The code right.** The tool reads `writable` of the draft files. When a version holds code files and the right is missing, the refusal comes before the card. The store checks again.
8. **The flags.** The pack needs `TOOL_PACKS`, and the routes need `STUDIO_REVISIONS_ORGS`. This slice adds no flag.
9. **Sensitive data on the card (task 6706).** A changed field level and a changed `access` each get a line. The card compares what each role reads and may change, before and after, and it names each sensitive field. A record type that comes back names who reads it. A line that makes data more open comes first, and no cap hides it.
10. **The words of the pack (task 6706).** The name of a Metorite app, as "the Tasks app", does not load the pack. "App" inside another noun does not load it either.

A restore changes the draft only. The live app changes at a publish.

### Act 2, the run-as consent

A mode on the tools of the pack `studio-approvals`, over the two routes of STU-B6c-3. It adds no tool. It needs its own audit.

## Not in scope

- Share, unshare, uninstall and the sidebar pin. Rows [SHARE-3a](SHARE-3a.md) and [SHARE-3b](SHARE-3b.md) hold them.
- The code right. Task 5031 holds answer (b), but [J7](J7.md) says that no chat tool writes it. Amend J7 first.
- The CSV import. Its route takes only a direct click of a person, so it needs its own design.
- The step label of the tool in the chat, and the refresh of an open Studio page after a restore. Both are frontend files.

## Done when

1. The list gives one page with a cursor and the count of the rest. It frames the text that people wrote.
2. A restore shows one card in every chat, with the app, the version, its date and what changes.
3. Only `approved` sends the POST. Declined, timed out and no person present change nothing, and the answer says so.
4. `draft_changed`, `revert_drops_live`, the 403 of the code right and the 404 of the flag change nothing. The answer carries the text of the server.
5. Another member and another organization get the answer of an app that does not exist.
6. The two revision routes are `COVERED` in `chat_parity.py`, and `DEBT_CEILING` of studio is 11. Act 2 takes it to 9.

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_revision_tool.py tests/unit/test_studio_revision_tool_r8.py tests/unit/test_studio_revision_routes_r8.py
timeout 900 uv run pytest -q tests/unit/test_chat_parity.py tests/unit/test_tool_packs_choice.py tests/unit/test_tool_packs_registry.py tests/unit/test_studio_split_matrix.py tests/unit/test_read_tool_paging.py
```

Fences (R7): `tests/unit/test_studio_revision_tool.py` and `tests/unit/test_studio_revision_tool_r8.py` (R8). Each file names its mutations.
