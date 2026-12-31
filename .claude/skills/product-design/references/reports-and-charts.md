# Reports and charts

Choose the form by the question. Choose the colour last.

`project-docs/specs/projects_reports.md` owns the reports of Projects: the
sections, their order, the builder and who may see what. It wins over this file.
This file is for a new report, or for a change that the owner approved.

## The shape of a report

1. **The answer**, in one or two sentences.
2. **The proof**, in one picture that a reader can check.
3. **What to act on.** Real tasks, with an owner and a date. Each row opens.
4. **What changed** in the period.
5. **The rest**, folded or lower on the page.

A reader who stops after part 1 must leave with the right idea. A report that
opens with "Not enough history" puts its weakest part first. Move that part
down, and say in one line what it needs.

**Start a new report from a question, not from its parts.** "What slipped, and
why?" is a choice that a member can make. A wall of 13 section names is not.
Offer the parts as a second step.

## Which form

| The reader asks | Form | Not |
|---|---|---|
| Where does each one stand in time? | One lane for each item, on one shared date axis, with a line for today | A table of dates |
| Did the date move, and how far? | The first date as a faint mark, a line, then the date now | Two date columns |
| Does this plan keep its dates? | A milestone trend chart: the report day across, the planned date up. A flat line held. A climbing line slipped | A list of edits |
| How much is done? | "2 of 4 done", with a thin bar | A ring for each row |
| Which is largest? | Bars from one line, largest first, in one colour | A pie |
| One number now | A number with its period | A chart with one bar |
| Is one different from the rest? | One in the accent, the rest in gray | A colour for each |
| More than seven groups | A table, or the top six and "Other" | More colours |

## Rules for each chart

- **One scale.** Never put two different scales on one chart.
- **A state has a shape and a word**, not only a colour. Take the hue from
  `src/lib/statusAccent.ts`.
- **Text keeps the text colour.** The mark beside it carries the state.
- **Label the end or the odd one**, not each point. Put the rest in the tooltip
  and the table.
- **Draw the grid as solid hairlines.** Lines are 2 px. Bars are 24 px or less.
- **Axis labels sit over the marks that they name.** Check this on the capture.
- **A tooltip also opens on keyboard focus.** No fact lives only in a tooltip.
- **A phone gets its own form.** Drop the chart for lanes or a list when its
  labels fall under 12 px.
- **An email has no colour and no chart.** The words must carry it alone.
- **Gray means context.** "No milestone" is gray. It is not a warning.

## Honest figures

- Say what a figure counts, and from when. Each count opens its list.
- "Unknown" and 0 are different. Write the reason for "unknown".
- Follow the owning spec for work that the reader cannot open. By default, leave
  it out. Where a spec counts it, say so, and never show its name.
- Never rank people. Show load, and who waits for whom.
- Do not say "because". Say what happened on the same day, and let the reader
  decide.
- An update for a client has no staff names, no task counts and no internal
  notes. A person checks it before it goes out.

Source for the trend chart: microtool.de, "Milestone Trend Analysis", read on
2026-12-30.
