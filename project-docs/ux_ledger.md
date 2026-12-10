# The UX ledger

Each row is one UX complaint of the owner. Each row names the rule that now
catches it and a fixture that shows the defect. Task 5593 (STU-UX-2) seeded
it on 2026-12-08.

## The rules of this ledger

1. Add a row when the owner names a UX defect.
2. Write the complaint as a summary. Put a phrase in quotes only when the
   owner said it in those words.
3. Name a rule of `workbench/control_plane/UX_RUBRIC.md`. When no rule
   catches the defect, add a rule. When no test can catch it, add an advisory
   rubric line, and say so in the row.
4. Name a fixture. The path starts at `workbench/control_plane/`. The fixture
   is static HTML that shows the defect.

**Fence.** The "the UX ledger" block of
`workbench/control_plane/src/lib/theme/uxLint.test.ts` reads this table. It
fails when a fixture does not exist, or when the lint does not report each
named rule on that fixture.

## Ledger

| Date | Complaint (summary) | Rule | Fixture |
|---|---|---|---|
| 2026-12-08 | An installed app opens on its install card, and the app's own content comes below it (STU-UX-1) | U4 | `e2e/visual/ux-fixtures/install-card.html` |
| 2026-12-08 | The cards show raw keys and internal terms where a member expects plain names | U1, U2 | `e2e/visual/ux-fixtures/raw-keys-cards.html` |
| 2026-12-08 | The app grid cuts the names of apps with an ellipsis | U5 | `e2e/visual/ux-fixtures/app-grid-cut-names.html` |
| 2026-12-08 | A choice shows "(Recommended)" on two options | U9 | `e2e/visual/ux-fixtures/recommended-twice.html` |
| 2026-12-08 | The receipts of the assistant sit bunched at the bottom of its reply | U10 | `e2e/visual/ux-fixtures/receipts-bunched.html` |
| 2026-12-08 | The steps of the assistant read "Used studio patch", which names a tool and not what it did | U11 | `e2e/visual/ux-fixtures/used-tool-steps.html` |
| 2026-12-08 | A draft app page showed a note for a builder ("the door refused the call, so read its reason") to a member | U12 | `e2e/visual/ux-fixtures/developer-words.html` |
| 2026-12-08 | In an app's search field, "The search icon sits over the word Search". The field has no room for its icon | U13 | `e2e/visual/ux-fixtures/icon-over-field-text.html` |
| 2026-12-08 | The sidebar of pages of an app draws above the page and not beside it, at a desktop width | U14 | `e2e/visual/ux-fixtures/sidebar-stacked.html` |
| 2026-12-09 | The approval dialog of a connector read "Pair a local connector" (LCJ-2, task 5679). It now reads "Connect a computer", then "Connect Tally from <computer>" | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-09 | The name field of that dialog said "The registry name". It now says the name fills itself and shows in Connections (LCJ-2) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-09 | The refusals and row lines said "Local connectors are not on", "pair again" and "not paired". They now say "connect" and "computer" (LCJ-2). "MCP" and "port" are banned in the connector screens only, fenced by the dialog test | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The row of a linked computer in Connections read "MCP · Integrations · Org". It now reads "Aroh Connector · Integrations · Org" (LCJ-2c, task 5869). A real MCP server keeps "MCP" | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The approval dialog and the code step said "the program", "the connector" and "the customer's machine", and the replace warning said "This replaces the connector on <computer>". They now say "the Aroh Connector", "that computer" and "connection". The fact label "Machine" now reads "Computer" (LCJ-2c) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The data notice showed the admin "Draft text, waits on the owner". It now reads "Draft text, not final yet". The notice paragraphs stay draft text until the owner words them (LNK-Q2, LCJ-2c) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |

The install card fixture also breaks U1, U2, U3 and U8. Its fixed version,
`e2e/visual/ux-fixtures/install-card-fixed.html`, passes every rule.

The U13 fixed version is `e2e/visual/ux-fixtures/icon-over-field-text-fixed.html`,
and the U14 fixed version is `e2e/visual/ux-fixtures/sidebar-stacked-fixed.html`.
Both pass every rule. The U13 and U14 lints read the markup, so they can miss a
stylesheet that changes the layout. The frame layout lint of the Studio branch
(`layoutLint.ts`) reads the real styles, and it is the stronger guard there.
