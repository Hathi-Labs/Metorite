# BRAIN-3

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE (`enforcement-flip`)

Task: 6535

Rung: 1 of the group. After BRAIN-2b. Demo: Mira makes the PDF of one record, and the member opens it.

🔨 **BUILT, dark (2026-12-23, task 6535).** `STUDIO_CHAT_RENDER_ORGS` ships empty, and the flip stays with the owner. The build makes these choices, where the row names no detail:

- A refusal that a second try keeps closes the request, as task 5937 does. So a 409 `app_changed`, a 413 and a 422 close it too. A 423, a 429 and a 5xx leave it approved.
- Session A tests the approval with the one spend statement, in a SAVEPOINT that always rolls back.
- When the PDF replaces a file, the card says: "You cannot undo this: the old file is deleted." The class stays B. Each other card keeps its line.
- The stamp covers the record, and not its lines. The card says: "The PDF shows the record and its lines at the time it is made."
- A viewer of an install gets `read_only` for a chat render, also with a role that writes the object (SHARE-1a). SHARE-1c-1 kept that: it opens an object write only.
- With the flag on, an update with a `request_id` always reads the stored request first. So the package id and the object name with it are legal, and they must match.

**BRAIN-F1 (2026-12-23, task 6636).** The stored call also holds the live version of the app. A publish between the card and the yes gives 409 `app_changed`, and it closes the request. The card names the old file. When `reader_hidden_keys` holds the title field, the card shows no file name and says "Removes a file".

Audit: 2026-12-23, GO-NARROWED. The logic half moved to B4b, which needs a decision first.

## What

**Mira makes the PDF of one record, after one card.**

1. **The tool.** `studio_record_update` gets the argument `pdf_field`. No tool is added. With `pdf_field`, the call takes the record id and no `data`.
2. **The action.** The tool finds the declared `object:<name>.render` and posts `{id, field}` with `ask=1`.
3. **The ask.** The door runs the checks of `_render_read` and opens one class B card. It starts no child process. The card names the object, the field and the file that the PDF replaces. The stored call holds the stamp of the record in `if_match`.
4. **The spend.** Session A checks the approval and the digest of the request. The PDF is made with no session and no writer slot. Session B spends the request, writes the file and writes the audit row in one transaction. A refused write rolls the spend back.
5. **A record that moved** after the ask gives 409 `record_changed`. The request closes with `close_unrun`.
6. **The door sets.** `render` stays out of `DIRECT_EXECUTORS` and `DELEGATED_EXECUTORS`. So a workflow cannot reach it.
7. **The history** names the agent and the request id.
8. **The resend.** The tool accepts only the `request_id` for a render. Its client limit is 45 s.
9. **The file.** The result holds the ids, the name and the size. `StudioToolCards.tsx` shows one file card with the link of `recordFileUrl`. The chat stores no copy, because a copy escapes the access check of `get_record_file`.
10. **The flag** is `STUDIO_CHAT_RENDER_ORGS`, empty by default. Its one reader is in `acb_common/studio_flags.py`. It also needs `STUDIO_DOCUMENTS_ORGS` and `APP_REQUESTS_ORGS`.

This amends D13c point 4, where the door builds no card. The build also corrects the D13d comment in `chat_parity.py`.

## Not in scope

A logic action (B4b), a PDF by a viewer, a batch of PDFs, a template, and mail.

## Done when

1. An ask gives 202 and one card. It makes no PDF and no file row.
2. After the approval, one resend writes one file. The served bytes are a PDF.
3. A second resend gives `request_spent`. Two resends at once write one file.
4. A declined, an expired and a waiting request each start no child process.
5. A record that moved gives 409, keeps the old file and closes the request.
6. A failed render (429 or 503) keeps the old file, and the request stays approved.
7. An install viewer gets 403 `read_only`. A member of a second org gets 404, and cannot spend the request.
8. A paused app gives 423. A workflow write of a render is refused.
9. A member with no access gets 404 from the link in the chat.
10. With the flag off, `ask=1` gives 403 `approval_required`, and the tool refuses `pdf_field`.
11. A Studio turn holds at most 110 tools.

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest -q tests/unit/test_studio_document_render.py tests/unit/test_studio_document_render_r8.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_record_writes.py tests/unit/test_studio_split_matrix.py tests/unit/test_pack_tokens.py tests/unit/test_chat_parity.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio/studioCardState.test.ts src/components/studio/StudioToolCards.test.ts src/lib/chatCardConformance.test.ts
```

Fences (R7): the build adds a file `test_studio_chat_render` with no database, and one with the ending `_r8` with two orgs.
