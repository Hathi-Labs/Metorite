# The Studio build eval: rubric, severity and method

**Status: ACTIVE.** Task 6522 (STU-EVAL-R5) moved this from the round 4 report of
2026-12-09 into the repo. The reviewer of each round reads this page first.
**Fence:** `tests/unit/test_studio_builds_eval.py`.

A round asks Mira for each app of `briefs.json` in the local Studio. Then a
reviewer who did not build scores each app. The reviewer is never the builder,
and never the session that runs the fix loop.

## 1. The score

Each app gets one whole number from 0 to 10.

- **Pass:** a score of 7 or more, with no P0 and no P1.
- **A P1 caps the score at 6.**
- **A P0 caps the score at 3.** Round 1 gave 3 to an app that showed "The
  screen did not load". Round 3 gave 1 to an app with no screen at all.

⚠️ The anchors below are **new in round 5**. Rounds 1 to 4 wrote down only the
two caps and the pass bar. The anchors come from the scores that those rounds
gave, so a round 5 score compares with them.

| Score | What it means | Example from rounds 1 to 4 |
|---|---|---|
| 9 to 10 | Only P3 polish is left. A good designer would ship it. | none yet |
| 8 | One or two small P2s. Every view of the brief works and the figures are right. | spares, round 4 |
| 7 | P2s only. A member can do the whole brief. | support-desk, round 4 |
| 4 to 6 | At least one P1: a main screen is wrong or empty, or a main write fails. | expense-claims, round 4 |
| 1 to 3 | A P0: no screen, the app does not open, or the main flow is dead. | purchase-requests, round 3 |

### What the score looks at

Each score weighs these six parts. Name the evidence of each part (a capture
or file:line) in the report.

1. **The brief.** Each view, record and rule that the brief asks for exists
   and works.
2. **The data.** The figures agree with the samples. A save writes what the
   screen shows.
3. **The states.** The empty state, the error state and the loading state
   each read well.
4. **The look.** The app uses the one look of the kit, in light and dark, at
   1600 and at 390. No text is cut with no cue.
5. **The graphics.** Icons fit their meaning. A chart is readable and its
   colours follow the meaning of a status. An empty state has a clear graphic
   or clear words. ⚠️ Task 6523 adds app images later. Until it lands, an app
   with no image is not marked down.
6. **The access.** Each control has a label. The keyboard reaches each
   control, and the focus ring shows (see §4, the walk with `@key:Tab`).

## 2. Severity

- **P0.** The app does not open, shows no screen, or the main flow of the brief
  cannot happen in the live app.
- **P1.** A main screen of the brief shows wrong data or no data. A main write
  fails. A total is wrong. A member cannot reach a view that the brief asks for.
- **P2.** A member sees the defect, but can still do the brief. Examples: cut
  text, a repeated title, two search boxes, a role that the screen does not
  check, a fault of the preview that empties one filter.
- **P3.** Polish: a plural, a raw email where a name fits, a colour that does
  not match the meaning of a status.

### The calls that rounds 3 and 4 made (keep them)

1. A board that hides half or more of its stage columns **with no cue** is P1.
   With a "N more stages" cue, it is P2.
2. A file field that a screen fakes is P2, unless the fake blocks the main write
   of the app. Then it is P1.
3. A hard-coded date is P1 when a feature of the brief depends on it, such as a
   weekly summary. It is P2 when it only stamps a secondary field.
4. A fault of the harness that the member sees in the preview counts in the
   result of the app. It is P1 when it empties a main screen, and P2 when it
   empties one filter chip.

When a score rests on one of these calls, say so in the report, and give the
score that the other reading gives.

## 3. Owner tags

Each finding names the part that must change:

- **[Mira]** the screen code and the samples that Mira wrote.
- **[kit]** `@cc/ui/blocks`, in `workbench/control_plane/src/lib/studio/kit/`.
- **[harness]** the IDE preview, the screen check and the build flow.
- **[rules]** `_STUDIO_CODE_RULES` in `packages/acb_skills/acb_skills/tool_packs.py`.

A fix goes to [rules], [kit] or [harness], never to one app by hand. The fix
loop rebuilds the app, so a fix that only Mira's code holds is lost.

## 4. Method

1. **Look at every capture** that `run.sh` made in `results/<round>/<slug>/`:
   - `<round>-desktop.png`, the IDE at 1600 x 1000.
   - `<round>-ide-phone.png`, the IDE with its Phone toggle on.
   - `<round>-phone.png`, the IDE at 390 x 844.
   - `<round>-page-desktop.png` and `<round>-page-phone.png`, the app page.
     A published app reads the live store there, which is empty until a
     member adds rows. Judge the content on the IDE Draft view.
   - `<round>-dark-desktop.png` and `<round>-dark-phone.png`, the IDE in the
     dark look.
   - `<round>-walk-*.png` and `<round>-phone-walk-*.png`, one capture for each
     nav item and tab of the IDE Draft view, at 1600 and at 390. A line with
     "MISS:" in the walk log is a click that did not land: do not trust its
     capture.
   - `<round>-notes.txt`, `<round>-walk.txt` and `<round>-samples.txt`: the
     frame text, the console errors and the preview rows.
2. **Walk more where the captures stop** (owner, 2026-12-23: "review them
   properly"). Use `walk.cjs` with named steps:
   - every view, tab and dialog, and one record of each object. Close each
     record with Escape and with its Close button.
   - the keyboard: `@key:Tab` several times from the top of the app. Each
     step logs the focused control and its outline. A control that takes the
     focus with no visible ring is a finding.
   - the dark look: the last argument `ide:dark` or `page:dark`.
   - 390 px: the size `390x844`.
   - the empty state: a search with no match, or a filter with no row.
   - **one real save through the approval card**: open the form of the main
     object, fill it (`@fill:Label:value`), press its Save, then `@approve`.
     Then show that the new row is there. Use the Live view of the IDE when
     the app is published. The Draft view keeps nothing ("Draft · test data.
     Try anything, nothing is saved."), so a save there proves the form only.
     Say which view the save used.
3. **Read the code** in `files.json` for each finding that a capture cannot
   show, such as a write shape or a role check.
4. **Check the figures by hand** against the samples of the manifest
   (`package-record.json`). Say which totals you checked.
5. **Make no other write.** Apart from the one save of step 2, click only nav
   items, tabs, rows, filter chips, Escape and Close. Never press Send or
   Move, and never drag a card.
6. **Mark each finding** as "seen live" or "from code".
7. **Under load,** give a page up to 100 s, and take a blank capture again once.
   No finding may rest on a page that did not paint.

## 5. The report

Post one table on the task for each round, with one column for each round so
far:

| App | R1 | R2 | R3 | R4 | R5 | Result | Top 2 problems |
|---|---|---|---|---|---|---|---|

Under the table, give:

- The pass count, and the average of the apps that every round scored.
- The spend of the round in USD, from `results/<round>/spend.txt`.
- The served SHA, from `results/<round>/round.txt`.
- The findings by owner tag, each with a file and line.
- The three best things to keep, and the five fixes that raise the most apps.
- The round before: what is fixed, what is kept and what is worse.

## 6. Known false hits of `mech_check.py`

The regexes are frozen since round 3, so the rounds compare. Round 4 opened
every hit:

- **bare_write** matches a correct write. Read each hit.
- **number_on_money** matches the `Number(` inside a longer name, such as
  `formatNumber(` or `setNewPartNumber(`.
- **hardcoded_me** misses an email written as a form default.

## 7. The scores of rounds 1 to 4

Round 4 ran on 2026-12-09 (independent review). site-survey and
stl-cost-calculator did not build in round 4 (local database timeouts).

| App | R1 | R2 | R3 | R4 |
|---|---|---|---|---|
| support-desk | 6 | 6 | 6 | 7 |
| purchase-requests | 3 | 4 | 1 | 7 |
| expense-claims | 4 | 4 | 4 | 6 |
| hiring | 5 | 5 | 6 | 7 |
| spares | 7 | 5 | 6 | 8 |
| shipment-tracker | 6 | 5 | 6 | 6 |
| field-visits | 3 | 5 | 5 | 7 |
| site-survey | 7 | 3 | 7 | — |
| stl-cost-calculator | 8 | 6 | 6 | — |

The average of the seven apps that round 4 scored: R1 4.9, R2 4.9, R3 4.9,
R4 6.9. quote-builder and leave-planner start in round 5.
