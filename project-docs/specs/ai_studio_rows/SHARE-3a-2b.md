# SHARE-3a-2b

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-3a-2a. It merges dark (D218). Rung 2 (demo task 2893). Verified against code on 2026-12-28

## What

🔨 **BUILT, dark behind `NEXT_PUBLIC_STUDIO_SHARE` (2026-12-28, task 6862).** The owner preview is open on task 6530.

**Teams and Everyone (task 6862).** An owner with `studio:publish` adds, updates and removes a team or the company in the same window.

New files, in `workbench/control_plane/src`: `lib/studio/appPlace.ts` (the calls and the flow), `lib/studio/appPlaceModel.ts` (the words), `components/studio/AppPlace.tsx` (the rows and the card) and `components/studio/ShareFacts.tsx`.

Changed files: the files of SHARE-3a-2a, `lib/studio/installConsent.ts`, `components/studio/InstallWords.tsx` and `AppInstallBar.tsx`, `package-preview/page.tsx`, `AppFrame.tsx` and `build/components/ShellSheets.tsx`.

- Add shows the terms of `install/consent`. It reuses `ConsentBody` and the two calls of `installConsent.ts`.
- "Update" shows when a team or the company has an older version. It shows what the new version adds.
- A 202 says that the install waits for a review.
- A paused app cannot go to Everyone. Show the words of the server.
- A code app with no approval cannot go to a team. Offer "Ask for approval".
- "Remove" asks one time. A team that is gone can be removed.
- The window shows no count of people who lose a role.
- Before Everyone, the window names each other way that has roles. It says: "These roles stop for people who get the app through Everyone. Give the roles again."
- Before a team, it says that a new team starts with no roles.
- Before the removal of Everyone, it names the teams that show again, with their roles.
- A share that stays is named by the words of the audience after the act.
- After a removal in this window, a roles section does not say "The app is not shared in this way any more. Close this window". The window reads the audience again.
- With the flag on, hide the install button, the install panel and the IDE install. The end-date control stays.
- With the flag off, each screen is as before.

**One fact more from the server.** Some apps read CRM records, tasks or another app. In such an app no role can change a record.

- `share/check` sends `core` for each person, and `reads_apps` for the app. The package read sends `core` beside `can`.
- The card, the read-only sentence and the card of the chat then say that only the owner can change records. They do not ask for a role.
- A viewer with no role costs no extra read. So the page knows only the CRM records and the tasks of the installed version. For a read of another app, the page still asks for a role.
- These keys are new and additive. The package read sends `core` only where it sends `can`, so the roles flag gates it.

Out: a new route, a change to a right or to a door, the transfer, and an admin who does not own the app.

**Known limit.** A removal also deletes the values in fields that the app adds to tasks or CRM records (`package_field_value`). No screen writes these values today. The slice that adds such a screen must add the sentence to this card.

**Parity.** `DELETE .../install` gets one debt row `P-9`, with task 6863 (SHARE-3a-5) in the row.

Verify: the commands of SHARE-3a-2a, and `uv run pytest tests/unit/test_studio_package_install_r8.py -q` on a database.

## Done when

A vitest proves add, update, remove, a 202, each 409, a paused app, a code app and flag off. With the flag on, no screen shows "Install for the team". The owner approves the captures on task 6530. They are in light and dark, at 1440 and 390, in compact density and with a changed accent
