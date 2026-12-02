# J2b-3c

Tier: HIGH

Gate: AGENT-SAFE. Dark behind the `studio-approvals` pack, `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`

## What

🔨 **BUILT, dark (2026-12-02, task 4290, slice A).** **The approve card shows what the app can do.** A second member judges the app of another member for the whole organization. So the chat card of `studio_approve` (`_move_card` in `acb_skills/studio_tools.py`) adds the rows of `_approve_rows` after the summary of J2b-3a.

The rows are each action as `- «id» uses «uses» (class X)`, the riskiest first, and each connection with its name, the account that `connection_as` resolves and every scope. One row holds the roles, and one row holds the runtime kind and its packages. The terms of `studio_consent.consent` follow, through `_consent_rows`: the reads, the writes, the sends (with the workflow triggers), the viewers and the hooks. The skill description and the skill instructions are long rows, because the model reads both at run time. A row counts each character that the card drops.

The rules and shapes do not fold to counts only. After a count for each part, one short row names each rule kind of each object with the words of `studio_consent.RULE_REACH`. So a timer rule shows as a rule that runs with no member. The approve card does not use the words of the install screen. The install card keeps its folded rows.

The class comes from `studio_manifest.action_class`, the one rule. The approve accepts only A, B and C. An action of class X or of no class refuses the approve. The card never shows it.

An object op takes `OBJECT_OP_CLASSES`, and each other `uses` takes the class of the catalog row. The gateway (`_named_row` of `routes/studio/actions.py`) calls the same function. `_check_view_source` keeps its own shape, and a parity test holds the two equal. The approve reads `GET /studio/actions` as the member, less the rows of the member's own packages, as `catalog_rows()` gives it.

The approve refuses with no card and no POST, and its sentence points to `/studio/approvals`, in four cases. The catalog read fails. An action has class X or no class. The short rows do not fit on one card (`CardWontFit`). The card is cut, in EVERY chat, which covers a cut description and cut instructions.

In a chat with no card channel (`no_card`), the approve gives the card text back inside ONE `UntrustedFrame`. Its note says that a member wrote the description and the instructions, and that the text is data.

Each manifest string goes through `_shown_count`, the description too, so a newline or a guillemet cannot forge a row. The rule of `hidden_text` still refuses a row with a hidden character before the card, and this slice adds no second rule. The reject card stays the bounded summary of J2b-3a, and it reads no catalog.

The outline of the save, publish and package cards now names an object connection by its name and its declared account. It never prints the Python text of a dict. The cap of 80 characters on a name holds.

**Rung and demo (R10).** Rung: the org approval of an app (J2b). Demo: an approver asks Mira to approve a pending app. The card lists each action with its class, each connection with every scope, the roles, the runtime and the instructions. An app that cannot fit gets a sentence that points to `/studio/approvals`.

**Not in this slice.** Slice B, task 4926, owns the web approvals screen. It is the owner of the promise that the screen shows the same facts. The screen does not show them yet.

## Done when

The approve card of a rich manifest shows each named row whole, the skill description included. A timer rule shows its kind and what it can do. Each part of `consent(manifest)` that is not empty has a row under its label of `CONSENT_LABELS`. Six cases refuse with no card and no POST. Three are short rows over the room, a cut description and cut instructions. The other three are a class X action, an action with no class and a failed catalog read.

The approver's own package row never gives the class. A hostile action id, scope or description cannot forge a row. A `no_card` approve frames the card text. The reject card stays bounded. Fences: section 6c of `test_studio_package_approval_tools.py`, the `action_class` tests of `test_studio_manifest.py`, and the R8 twin `test_studio_package_approval_tools_r8.py` (with a `logic:` action against the real catalog route)
