# J2b-4b

Tier: STD

Gate: UI, D145 preview first. After J2b-4a

## What

🔨 **BUILT, dark (2026-11-15, task 3377). Owner preview and four captures are left.** **A real approvals screen** at `/studio/approvals`. It is a sub-page of Studio under the `studio` gate. `?pkg=<uuid>&v=<n>` opens one pending version.

The rule of this screen: an approver sees everything that they approve.

The holder reads the app name, the version, who asked and when. A long name wraps in the heading (`PageHeader` `wrapTitle`). A plain summary lists objects and fields, actions, connections and pages. Each action names what it uses. Each connection names its account (`org`, `member` or the default) and its scopes.

A list of the summary stops at 40 rows and then says "And N more. See the raw manifest."

The raw manifest sits in a folded block, as plain text, with its own scroll. It shows each invisible character as a visible `\uXXXX` escape, in keys and in values. That covers bidi marks, zero-width marks, C1 controls, line separators, the soft hyphen and the byte order mark. The summary turns the same characters into spaces. No manifest text is HTML or markdown.

The server stores at most 262,144 bytes of compact JSON (`MAX_MANIFEST_BYTES` in `gateway/studio/packages_store.py`, equal to `MAX_DOC_BYTES` in `acb_common/studio_manifest.py`). The page shows up to three times that many characters, so it never cuts a manifest that the server took. A long manifest shows with no indents, and a note says so. If the page must cut, Approve turns off and a note says why.

Below the `lg` breakpoint, a deep link or a pick scrolls the detail into view once. A 409 on Approve or Reject loads the list again, so a version that another member decided goes away.

Approve and Reject ask through `ConfirmDialog`. They call the J2b-1 routes through the `/api/studio` proxy (`lib/studio/approvalsApi.ts`). Neither route takes a body, so a reject has no reason. The owner and the publisher see no button and read one sentence. A member without `studio:publish` reads the sentence of the 403.

The Needs-you row of J2b-4a now opens `/studio/approvals?pkg=<id>&v=<n>`. No migration, no flag, no nav entry. Fences: `approvalsModel.test.ts`, `ApprovalDetail.test.ts`, `approvalsApi.test.ts`, `test_shell_needs.py` and `test_shell_needs_r8.py`

## Done when

A holder opens the row and lands on the pending version

**Notes from the verifier (2026-11-15, no defect):** (1) Fixed: `clip` now also turns bidi overrides and zero-width marks into spaces. (2) The server lets the owner and the publisher REJECT their own pending version (J2b-1 docstring), but the screen hides Reject for them, so an owner cannot withdraw a pending version here. Decide in a follow-up whether to show Reject only. (3) `ApprovalDetail.test.ts` now draws the detail with `renderToStaticMarkup`. The rule that the owner sees no button stays fenced at model level (`standing()`).

**Review fixes (2026-11-28, PR 2406):** the raw block shows invisible characters as escapes. The page cap is above the server cap, and a cut turns Approve off. The summary names `uses`, `as` and `scopes`, and a cut list points at the raw manifest. A phone scrolls to the detail. A 409 loads the list again. The heading wraps.
