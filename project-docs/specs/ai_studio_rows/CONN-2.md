# CONN-2

Tier: HIGH

Gate: AGENT-SAFE. After CONN-1. Dark behind `STUDIO_CONNECTION_READS_ORGS`. No migration.

🔨 **BUILT, dark (2026-12-31, task 7421).** Demo: an admin approves the account on `/studio/approvals`, and the app shows rows.

## What

**The approval screen names the connection and whose account it is.** `GET /studio/approvals` adds two facts while the flag holds the org:

- `accounts` on each version: the org connections that the version names, with the connected accounts of each. An account holds the id, the consent id, the name of the person who connected it, and how it signs in. It holds no URL, no key and no scope list.
- `account_approvals`: each approved version that waits for the approval of an account. It is the version of a live org install, or the live version of an app that another member approved and nobody installed yet. A self-approved install, a new version, a reconnect and an approve that stopped half-way each put a row here.

"Needs you" shows one row for each version whose account waits, to each holder who can approve it. The approvals screen has no other entrance.

The screen calls the route of I9b-2, `POST /studio/packages/{id}/versions/{n}/approval/account`.

## The rules

1. A holder of `studio:publish` approves. The owner of the app and the publisher of the version cannot (task 3169). The screen says so in plain words, and the route refuses them.
2. A reconnect writes a new consent, so the version waits again.
3. A version of code that only its owner approved sends the hash of the files on screen (STU-CF-1a).
4. The account route approves no code (CE-4a). So a version with files takes two steps on the page. The first step approves its code, with the hash on screen. The second step approves its account.
5. The second step can fail. The page then says that the version is approved and that its account still waits. The row stays in the list as "Its account waits". It names the account of now, so the next press can end it.

## Known limit

An approved app that the company uninstalled stays in the list while its account waits. An archive of the app removes the row.

## Non-goals

A Reconnect in the app (CONN-4). A chat tool that approves the account.

## Done when

After the approval, the 409 of the app turns into rows. After a reconnect, the app answers 409 again, and the version is back on the screen. Fences: the two files of CONN-1, `approvalsModel.test.ts`, `approvalsApi.test.ts`, `ApprovalDetail.test.ts` and `page.live.test.tsx`. The Needs-you row: `test_r8_needs_you_shows_the_account_that_waits_to_another_holder`.
