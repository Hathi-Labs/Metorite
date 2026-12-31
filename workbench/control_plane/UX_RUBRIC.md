# The UX rubric

This file is the scale for the words, the order and the weight of a screen.
`DESIGN_SYSTEM.md` owns the look. This file owns what a member reads first,
and how plain it is. Task 5593 (STU-UX-2) made it on 2026-12-08, after the
owner said that the harness did not make sure that a screen follows the UX
rules.

## The six owner rules (2026-12-08)

The owner gave six rules. Each row below names the rule it comes from, or a
dated complaint from `project-docs/ux_ledger.md`.

1. Few terms.
2. A setup screen shows the result.
3. Setup takes one click.
4. AI copy is plain.
5. An error says what to do.
6. The app comes first, and the admin comes second.

## How to use it

1. Run the `visual-review` skill. The rig runs the UX lint on each capture.
   It writes `<capture>.ux.txt` beside each PNG.
2. A reviewer who did not build the change scores the captures against
   each row. The reviewer gives each finding the rank of its row.
3. A P0 or a P1 finding blocks the change. Fix it, and capture again.
4. Write the result on the "UX review:" line of the PR body.

The lint runs as a warning by default. Set `UX_LINT=fail` and a P0 or P1
finding of the lint fails the capture run. `UX_LINT=off` skips the lint.

Mira's look step and the example scoring of task 5554 use this rubric. That
wiring is not built yet.

## The rows

A row with a fence has a test in
`workbench/control_plane/src/lib/theme/uxLint.test.ts`. The fence names the
`describe` block of that test. An advisory row has no test. A reviewer
checks it by eye.

| Id | Rule | Source | Rank | Fence |
|---|---|---|---|---|
| U1 | No member-visible snake_case or dotted id, such as `ticket_reply` or `object:x.list`. An email, a URL, a file name, a version and `e.g.` pass | few terms | P1 | `uxLint.test.ts` › U1 |
| U2 | No raw internal term: "ops:", "Kind", "Action sets", "View sources", "slug", "manifest", "local connector", "registry name", "pair", "which agent has what", "skill families", "agent scope", "tool context", or the marks « and ». "MCP" and "port" are banned in the connector screens only, and `ConnectorPairModal.test.tsx` fences them | few terms | P1 | `uxLint.test.ts` › U2 |
| U3 | No list of 3 or more rows that say "None" or "None yet" | a setup screen shows the result | P2 | `uxLint.test.ts` › U3 |
| U4 | The first viewport of an app page shows the app's own content, not a settings, install or lifetime card | the app first, the admin second | P1 | `uxLint.test.ts` › U4 |
| U5 | No name cut with an ellipsis where it could wrap | complaint 2026-12-08, cut names in the app grid | P2 | `uxLint.test.ts` › U5 |
| U6 | Each error state names what to do | an error says what to do | P1 | `uxLint.test.ts` › U6 |
| U7 | At most one main button (the `primary` variant) in a view | setup takes one click | P2 | `uxLint.test.ts` › U7 |
| U8 | No count of internal parts, such as "3 parts" or "10 fields", without plain words | few terms | P2 | `uxLint.test.ts` › U8 |
| U9 | One "(Recommended)" mark in a choice | complaint 2026-12-08, the duplicate "(Recommended)" | P2 | `uxLint.test.ts` › U9 |
| U10 | A receipt sits beside its step, not bunched at the bottom of the reply | complaint 2026-12-08, receipts bunched at the bottom | P2 | `uxLint.test.ts` › U10 |
| U11 | A step receipt says what happened, not the tool name, such as "Used studio patch" | AI copy is plain | P1 | `uxLint.test.ts` › U11 |
| U12 | No developer words in member text: a phrase for a builder or a model, such as "the door refused the call", "read its reason", `based_on`, "package id" or "refresh the page and type continue". "Door 4" and "Call Asha" pass | complaint 2026-12-08, developer text in a draft app page | P1 | `uxLint.test.ts` › U12 |
| U13 | An icon does not cover the text of a field: an absolute icon with a `left-*` class needs a field with `pl-7` or more (or the same in `ps-` or `px-`) | complaint 2026-12-08, the search icon over the word Search | P1 | `uxLint.test.ts` › U13 |
| U14 | The sidebar of pages sits beside the page at a desktop width, not above it. The markup check finds a `flex-col` container with a nav sidebar, a main and no row rule | complaint 2026-12-08, the side panel above the page | P2 | `uxLint.test.ts` › U14 |
| U15 | No text under 12 px: a `text-[10px]` or `text-[11px]` class, or a `font-size` under 12 px, on an element that has its own text | complaint 2026-12-10, the Calendar settings drop-down held too much small text in one place | P2 | `uxLint.test.ts` › U15 |
| U16 | No GTD method word on Projects, My Day, Tasks, Calendar or a task card: "Clarify", "Re-clarify", "Tickler", "Mind sweep", "Actionable", "Someday", "Waiting For", "next physical", "Next action", "Trigger list" or "Un-snooze". The plain words are in `viewTitles.ts`. Text that a member wrote passes when it has `data-ux="member"`, and a chat answer passes | plain words for a first-time user, `one_projects_app.md` §9f.4 (2026-12-23) | P1 | `uxLint.test.ts` › U16 |
| J1 | A setup screen shows what the setup makes: the app, the record or the result. It does not show only a form | a setup screen shows the result | P1 | advisory |
| J2 | Setup needs one click from the place where the member starts. A second step asks only for what the app cannot guess | setup takes one click | P1 | advisory |
| J3 | The app comes first in the navigation and on the page. An admin view is one click away, never the landing view | the app first, the admin second | P1 | advisory |
| J4 | The assistant's words are plain. It names what it did and what the member sees next, with no tool, field or model name | AI copy is plain | P1 | advisory |
| J5 | One thing has one name on each screen. A screen adds no new term when a known one fits | few terms | P2 | advisory |
| J6 | A place that shows a test copy and the real thing says which one is on the screen, in words and with a mark, and never by colour alone | the owner, 2026-12-10: "What is a mockup? What is the actual app?" (task 6019) | P1 | advisory |
| J7 | The top of a new or a reshaped report, dashboard or overview says the answer in a sentence. A row of number tiles alone is not an answer. A surface whose ACTIVE spec sets another top passes, such as the Overview of `projects_reports.md` §6.8 | the owner, 2026-12-30: the report design "can be much better" (task 7344) | P1 | advisory |
| J8 | A new surface extends the parts that the app has. It does not add a second list, report or dashboard beside them | the owner, 2026-12-30: "Shouldn't we be expanding that?" (task 7344) | P1 | advisory |
| J9 | The blocks of a screen differ in weight, by how much each one helps the reader. One block leads. Equal boxes in a stack fail this row | the owner, 2026-12-30 (task 7344) | P2 | advisory |
| J10 | A phone gets a form made for it. A desktop chart that shrinks until its labels are under 12 px fails this row | the look pass of 2026-12-30 (task 7344) | P1 | advisory |

## The ranks

The ranks are the scale of the `visual-review` skill.

| Rank | What it is | Blocks |
|---|---|---|
| P0 | Broken. The member cannot do the task | Yes |
| P1 | Wrong. The member reads an internal word, sees the admin first, or gets no next step | Yes |
| P2 | Polish. The screen works, and it reads worse than it could | No |
| P3 | Preference | No |

## What the lint cannot see

- The words in an attribute: a placeholder, a tooltip or an `aria-label`.
- Whether a plain word is the right word. A reviewer checks J4 and J5.
- A page that wraps all its content in one block with an app heading. U4
  then reads the whole page as app content. Mark the blocks with
  `data-ux="app"` and `data-ux="admin"`.
- The order of the navigation. J3 is advisory.

`e2e/visual/uxRules.ts` holds the markers and the exclusions of each rule.
