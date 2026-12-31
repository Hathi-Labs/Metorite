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
| 2026-12-10 | The setup page said "TallyPrime has no company open. Open one, then go back." It now says "No company is open in TallyPrime. Open one in TallyPrime. Then press Back and Continue." (LCJ-2b, task 5852) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | A line of the setup page said "TallyPrime found on this computer, but no company is open". It now says "TallyPrime is open, but no company is open in it. Open one in TallyPrime." (LCJ-2b) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The keep-running panel said "TallyPrime: <path>. An administrator sets this path." and showed "not set". It now says "TallyPrime path: <path>", or "not found yet. Ask your administrator for help." (LCJ-2b) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The two keep-running switches started off. They now start on until a person saves, and a saved choice always wins. The panel says "Turn both switches on." (LCJ-2b, a default and not a word) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The refusal of the switches said "Ask an administrator to set the path of TallyPrime (TALLY_EXE in the settings file)." It now says "This computer did not find TallyPrime. Ask your administrator for help." (LCJ-2b) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | When no administrator set the path but this computer found TallyPrime, the refusal of the sign-in switch said "This computer did not find TallyPrime." It now says "TallyPrime was found on this computer. An administrator must set its path before it starts at sign-in. Ask your administrator for help." (LCJ-2c) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | Refusals of the setup page said "Link mode is off. Set LINK_URL first.", "One pairing serves one kind.", "This machine has no pairing. Pair it first.", "A pairing runs already" and "Unlink first". They now say "connect", "connection" and "Disconnect it first" (LCJ-2b). The fence is `tests/unit/test_tally_bridge_words.py` | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The messages of the connect check said "The pairing start answered HTTP 500" and "The link poll answered". They now say "The connect start" and "The request check" (LCJ-2b) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The line for an expired code said "Start the pairing again." It now says "Connect again." (LCJ-2b) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |
| 2026-12-10 | The Calendar settings drop-down held too much in one 320 px place, and the owner had to scroll. It is now one window with four tabs (CAL-UX-1, task 6014). Its text is 12 px or more. The "too much in one place" half stays advisory (J5) | U15 | `e2e/visual/ux-fixtures/small-text-dropdown.html` |
| 2026-12-10 | The right side of the Calendar stacked the reminders over the tasks to schedule, in 10 and 11 px text, and it could not fold. It is now one panel with three tabs that folds (CAL-UX-4, task 6017). Its new text is 12 px or more. The "stacked, no choice of calendars" half stays advisory (J5) | U15 | `e2e/visual/ux-fixtures/calendar-side-stacked.html` |
| 2026-12-10 | Six lines could stack above the Calendar grid (now and next, connect a calendar, start your day, new invites, the declined switch, a note, unfinished tasks), and the grid jumped when one left. It is now one line of notices of a fixed height, with "2 more" (CAL-UX-3, task 6016). The "most one line" half stays advisory (J5). The 12 px floor of U15 binds the new line | U15 | `e2e/visual/ux-fixtures/calendar-notices-stacked.html` |
| 2026-12-10 | The chat had no words for a question about Tally books when the organization had no Tally computer. The line now says "No computer with TallyPrime is connected to this organization" and offers Connect Tally, with "connect" and "computer" and no "pair", "link" or "MCP" (LCJ-1f, task 5998) | U2 | `e2e/visual/ux-fixtures/connector-words.html` |

The install card fixture also breaks U1, U2, U3 and U8. Its fixed version,
`e2e/visual/ux-fixtures/install-card-fixed.html`, passes every rule.

The U13 fixed version is `e2e/visual/ux-fixtures/icon-over-field-text-fixed.html`,
and the U14 fixed version is `e2e/visual/ux-fixtures/sidebar-stacked-fixed.html`.
Both pass every rule. The U13 and U14 lints read the markup, so they can miss a
stylesheet that changes the layout. The frame layout lint of the Studio branch
(`layoutLint.ts`) reads the real styles, and it is the stronger guard there.
| 2026-12-10 | The Calendar bar held up to eight tools, and below 1536 px four of them were icons with no words. It is now "Plan my day" and "New" menus, the Day, Week and Month switch and Settings, each with words from 1280 px (CAL-UX-2, task 6015). The "each tool has words" half stays advisory (J5), and a test pins it. The 12 px floor of U15 binds the new bar | U15 | `e2e/visual/ux-fixtures/calendar-bar-icons.html` |
| 2026-12-23 | "Built-in skills" compared internal agents in a table, "Which agent has what", after D99 made one assistant. The page now says what the one assistant can do (INT-SHAPE, task 6557) | U2 | `e2e/visual/ux-fixtures/agents-matrix.html` |
| 2026-12-23 | The task inbox, My Day and the task cards used method words that a first-time user does not know: Clarify, Tickler, Mind sweep, Actionable, Someday. Each has a plain word now (PF-1, task 6576) | U16 | `e2e/visual/ux-fixtures/plain-words.html` |

## Complaints that no lint can catch

A picture and a reviewer catch these. The fence of the table needs a lint rule
for each row, so these entries stay here and need no fixture. Each entry names its advisory rubric row.

- **2026-12-30, the report mock (task 7336).** The owner said that the design
  "can be much better", and asked: "Don't we only have reports and reporting
  built into the product application? Shouldn't we be expanding that?" The mock
  was a flat list of milestones, and it ignored the reports that the app has.
  Rows J7, J8 and J9. The skill `product-design` (task 7344) now starts with the
  live screen.
