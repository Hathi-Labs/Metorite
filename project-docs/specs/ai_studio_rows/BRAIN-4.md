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
| 2. The run-as consent | BRAIN-4c, task 6719 | 🔨 BUILT, dark (2026-12-24) |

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

An owner can name a member on an org or group install (`run_as`). A run of the app with no person in it then reads as that member, after the member consents. The member now answers in the chat too.

**What a member sees.** The member asks "which apps run as me?". Mira lists the apps that name the member, with the scope, who named them and the answer now. The member then gives the consent, declines, or takes the consent back. One card shows each time.

1. **No new tool.** `studio_list_approvals` adds the `run_as` keys. `studio_install_package` takes `act` `consent` or `withdraw`. A decline is a withdraw before a consent. No route changes.
2. **The list.** A member with no `studio:publish` reads their own waits, and the refusal of the approvals moves to `approvals_refused`. The list shows 10 apps, the waits first, and counts the rest.
3. **The flag.** Only `GET /studio/run-as/consent` checks `STUDIO_RUN_AS_CONSENT_ORGS`. So each write reads it first. With the flag off, no card shows and nothing is sent.
4. **The card.** Code builds it from the reads of the call. It names the app, the scope, who named the member, and the member. It says that runs read with the access of the member. It says that the consent holds for later versions and has no end date. It says how to take the consent back, while the member still sees the app.
5. **The write.** Only `approved` writes. The tool reads the list again after the yes. A new namer, member, scope, time or state stops a consent.
   **A withdraw only takes a right away.** No rule of a consent stops it. A name with a hidden character gives a plain note on the card, and the card still shows. A failed name read, a cut list or a bad row does not stop it. A new namer or a new time does not stop it.
   Only two facts stop it. The list no longer names the member, or the flag is closed.
6. **The misses.** No app, another member, another organization, another scope and the closed flag get one sentence.
7. **The words.** The pack loads on "consent" and "as me" only beside an app of the member. The name of a Metorite app does not load it.

**The limits.**

- A race stays between the second read and the write. The route compares the member under its lock, and not the namer. So a person who names the same member again in that moment gets the consent.
- The list holds the installs that the member sees now. A member who left the group cannot take the consent back in the chat. The app reads the same list, so it cannot do it there either. Nothing is left to take back: [SHARE-4](SHARE-4.md) ends the consent when the member leaves the group. A member who joins again gets the question again.
- The list holds active installs only. So neither the chat nor the app can take back the consent for a paused install. The run refuses a paused install. After the resume, the consent is live again and the member can take it back.
- The run does not check `STUDIO_RUN_AS_CONSENT_ORGS`. So with the flag closed, an old consent stays live, and no surface can take it back.
- An open page of the app shows the new answer after a reload.
- A WhatsApp chat and a run with no person show no card, so nothing changes.

## Not in scope

- Share, unshare, uninstall and the sidebar pin. Rows [SHARE-3a](SHARE-3a.md) and [SHARE-3b](SHARE-3b.md) hold them.
- The choice of the run-as member, and a consent for each version.
- The code right. Task 5031 holds answer (b), but [J7](J7.md) says that no chat tool writes it. Amend J7 first.
- The CSV import. Its route takes only a direct click of a person, so it needs its own design.
- The step label of the tool in the chat, and the refresh of an open Studio page after a restore. Both are frontend files.

## Done when

1. The list gives one page with a cursor and the count of the rest. It frames the text that people wrote.
2. A restore shows one card in every chat, with the app, the version, its date and what changes.
3. Only `approved` sends the POST. Declined, timed out and no person present change nothing, and the answer says so.
4. `draft_changed`, `revert_drops_live`, the 403 of the code right and the 404 of the flag change nothing. The answer carries the text of the server.
5. Another member and another organization get the answer of an app that does not exist.
6. The two revision routes are `COVERED` in `chat_parity.py`, and `DEBT_CEILING` of studio was 11 after act 1.
7. The two run-as rows are `COVERED`, and `DEBT_CEILING` of studio is 10 after STU-ART-4 added one row.
8. Only the named member changes the stamp and the audit row, after one card and a second read.

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_revision_tool.py tests/unit/test_studio_revision_tool_r8.py tests/unit/test_studio_revision_routes_r8.py
timeout 900 uv run pytest -q tests/unit/test_studio_run_as_tool.py tests/unit/test_studio_run_as_tool_r8.py
timeout 900 uv run pytest -q tests/unit/test_chat_parity.py tests/unit/test_tool_packs_choice.py tests/unit/test_tool_packs_registry.py tests/unit/test_studio_split_matrix.py tests/unit/test_read_tool_paging.py
```

Fences (R7): `tests/unit/test_studio_revision_tool.py` and `tests/unit/test_studio_revision_tool_r8.py` (R8) for act 1, `tests/unit/test_studio_run_as_tool.py` and `tests/unit/test_studio_run_as_tool_r8.py` (R8) for act 2. Each file names its mutations.
