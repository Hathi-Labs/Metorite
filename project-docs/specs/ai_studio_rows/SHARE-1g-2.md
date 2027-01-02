# SHARE-1g-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1g-1. UI gate, D145 preview on task 6530

## What

🔨 **BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-25, task 6601). The owner approved the preview on 2026-12-27 (task 6530).** The parts are `components/studio/AppAccessDialog.tsx`, `lib/studio/appAccess.ts` (the calls and the flow of a save) and `lib/studio/appAccessModel.ts` (the words). Fences: the test beside each one.

A pick saves at once, and so does Remove. After a save that did not work, the choice stays on the screen with "Try again".

- A change of a role that a newer version dropped goes, and the dialog says so. So it blocks no later save. The same holds for "App editor" when it writes nothing any more.
- After a lost answer, a change that is not in the list says only that. The save can have failed, or another session can have taken the change out again.
- A removal that is not saved has "Keep", so the next save does not send it.
- A 401 says "You are signed out. Sign in again, then open this window."
- When an act ends, the focus is on a control that works, and the words of a problem scroll into view.
- One open of the dialog asks for the first names of the directory once, for all the roles.

**The screen of a member with no role.** The run in a browser found "No Jobs yet" for a member who may not read the jobs. This slice repairs it. `SHARE-1f.md` holds the rule.

**The dialog "Who can use this app" (task 6601).** One button in the owner bar of the app page opens it, in `package-preview/page.tsx` and in `AppFrame.tsx`. SHARE-3a-2a and SHARE-3a-2b add People, Teams and Everyone to the same dialog, so the owner has one place.

- It shows only for `controls.owner`, and only when the roles route answers 200, 403 or `install_not_found`. A plain 404 means that the flag is off. A 403 says "Ask an admin".
- It reads the installs from `GET .../audience` and the roles from `GET .../install/roles`. It computes no reach and no right in the client.
- With several installs, each has a section. One that does not count now says why, from `hidden_reason`.
- Each role says what it opens, from `can`: the verbs, the hidden fields and the row rule, with labels. Each limit speaks of this role alone, because two roles together can do more. The words are the ones of the card of the chat (task 7454). The labels come from the version of the answer. `+editor` shows as "App editor", and only when an object has no `access` and the server says that the role writes. It also shows when somebody holds it.
- `reach` holds the subjects of the stored map only. So the dialog cannot say, before a save, if a new person gets the role. The check of SHARE-1c-3a gives that fact.
- With `core`, the dialog says "Nobody but you can change records in this app, because it reads, or has read, records from outside the app." The reason holds for CRM records, tasks, another app and a connected service. An object in `changed` says that its roles stop until the install has the new version.
- An app with roles says that a person with no role sees no records of the objects with roles.
- A role in `gone` shows as "no longer in the app", and the next save leaves it out.
- A subject with `opens` false shows the reason. The words name no button that does not exist.
- A person with `studio` false also shows "has no AI Studio", whatever the reason is. A share alone does not help that person.
- A team and "Everyone who has this app" show the count, such as "3 of 12 people get this role". A zero shows the reason.
- ⚠️ A name is text of another person. The dialog shows it as text, through `visibleText` of `lib/studio/mcpToolsModel.ts`, and shows the address beside it. A team shows its slug beside the name.
- Each save sends `based_on` and then draws the answer of the server. A 409 reads again and says that the list changed. A 422 marks the entry in `place`.
- ⚠️ A 5xx or a lost answer of the PUT does not say that nothing was saved. The dialog reads again and compares the map with the one that it sent. It first puts its own map in the form of the server. That form has each subject in lower case, each list sorted with no double, and no role with an empty list. An equal map is a save. Else it says that the save did not work, and keeps the choice of the owner.
- After a save, `can`, `core`, `changed` and `reach` can be null. The dialog then keeps the map and says "Saved. The details did not load", with a "Read again" button. It draws no right and no count, and it never reads a null as "no".
- It uses `Modal`, `SearchPicker` and `fetchDirectory`. One fixed row is "Everyone who has this app". No control is new.
- `install/roles` and `audience` join `OWNER_ROUTES` in `viewerSurfaces.test.ts`. The read and the save of the roles get debt rows in `chat_parity.py`, and SHARE-1c-3 (task 6698) pays both. The chat tool `studio_app_people` sends the `audience` read already, so it covers that one.

Not here: a share, a team install, the transfer and the chat.

**The owner reads `SHARE-1f.md` before the flag goes on.** The preview also asks to accept the limit of 10 percent of the file storage for a member.

Verify: `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`, and `uv run pytest tests/unit/test_chat_parity.py -q`.

## Done when

An owner gives a person and a team a role, and takes it back. A vitest covers the save, the 409, the 422 on one entry and the flag off. It also covers a hidden install, `gone`, a person with no share and a CRM app. Two more cases are a 5xx or a lost answer after a save that worked, and an answer with null facts. The first one sends an address with a capital letter.

The owner approves the preview on task 6530. It shows the dialog. It also shows the app for a member with no role, a read role and a write role. The captures are in light and dark, at 1440 and 390. The flag flip is a separate question
