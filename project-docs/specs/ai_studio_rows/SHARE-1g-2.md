# SHARE-1g-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1g-1. UI gate, D145 preview on task 6530

## What

**The dialog "Who can use this app" (task 6601).** One button in the owner bar of the app page opens it, in `package-preview/page.tsx` and in `AppFrame.tsx`. SHARE-3a-2 adds Everyone, Teams and People to the same dialog, so the owner has one place.

- It shows only for `controls.owner`, and only when the roles route answers 200, 403 or `install_not_found`. A plain 404 means that the flag is off. A 403 says "Ask an admin".
- It reads the installs from `GET .../audience` and the roles from `GET .../install/roles`. It computes no reach and no right in the client.
- With several installs, each has a section. One that does not count now says why, from `hidden_reason`.
- Each role says what it opens, from `can`: the verbs, the hidden fields and the row rule, with labels. The labels come from the version of the answer. `+editor` shows only when an object has no `access`.
- With `core`, the dialog says that nobody but the owner changes records here. An object in `changed` says that its roles stop until the install has the new version.
- An app with roles says that a person with no role sees no records of the objects with roles.
- A role in `gone` shows as "no longer in the app", and the next save leaves it out.
- A subject with `opens` false shows the reason. The words name no button that does not exist.
- ⚠️ A team with `no_share` or `not_in_team` says who still gets the role. That is a member who also has a share, or who is also in the team of the install.
- ⚠️ A name is text of another person. The dialog shows it as text. It shows a name with a hidden character as SHARE-3a-3b does.
- Each save sends `based_on` and then draws the answer of the server. A 409 reads again and says that the list changed. A 422 marks the entry in `place`.
- It uses `Modal`, `SearchPicker` and `fetchDirectory`. One fixed row is "Everyone who has this app". No control is new.
- `install/roles` and `audience` join `OWNER_ROUTES` in `viewerSurfaces.test.ts`. The new requests get debt rows in `chat_parity.py`, and SHARE-1c-3 pays the two of the roles.

Not here: a share, a team install, the transfer and the chat.

**The owner reads `SHARE-1f.md` before the flag goes on.** The preview also asks to accept the limit of 10 percent of the file storage for a member.

Verify: `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`, and `uv run pytest tests/unit/test_chat_parity.py -q`.

## Done when

An owner gives a person and a team a role, and takes it back. A vitest covers the save, the 409, the 422 on one entry and the flag off. It also covers a hidden install, `gone`, a person with no share and a CRM app.

The owner approves the preview on task 6530. It shows the dialog. It also shows the app for a member with no role, a read role and a write role. The captures are in light and dark, at 1440 and 390. The flag flip is a separate question
