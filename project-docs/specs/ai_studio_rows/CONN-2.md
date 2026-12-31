# CONN-2

Tier: HIGH

Gate: AGENT-SAFE. After CONN-1. Dark behind `STUDIO_CONNECTION_READS_ORGS`. No migration.

🔨 **BUILT, dark (2026-12-31, task 7421).** Demo: an admin approves the account on `/studio/approvals`, and the app shows rows.

## What

**The approval screen names the connection and whose account it is.** `GET /studio/approvals` adds two facts while the flag holds the org:

- `accounts` on each version: the org connections that the version names, with the connected accounts of each. An account holds the id, the consent id, the name of the person who connected it, and how it signs in. It holds no URL, no key and no scope list.
- `account_approvals`: each approved version in a live org install that waits for the approval of an account. A self-approved install, a new version and a reconnect each put a row here.

"Needs you" shows one row for each version whose account waits, to each holder who can approve it. The approvals screen has no other entrance.

The screen calls the route of I9b-2, `POST /studio/packages/{id}/versions/{n}/approval/account`.

## The rules

1. A holder of `studio:publish` approves. The owner of the app and the publisher of the version cannot (task 3169). The screen says so in plain words, and the route refuses them.
2. A reconnect writes a new consent, so the version waits again.
3. A version of code that only its owner approved sends the hash of the files on screen (STU-CF-1a).

## Non-goals

A Reconnect in the app (CONN-4). A chat tool that approves the account.

## Done when

After the approval, the 409 of the app turns into rows. After a reconnect, the app answers 409 again, and the version is back on the screen. Fences: the two files of CONN-1, `approvalsModel.test.ts`, `approvalsApi.test.ts` and `ApprovalDetail.test.ts`. The Needs-you row: `test_r8_needs_you_shows_the_account_that_waits_to_another_holder`.
