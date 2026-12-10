# The full CRM plan, 2026-12

This folder is a research record (see `../README.md`). It owns no work and no
status. `specs/crm_complete.md` (CRX-0, task 2733) owns the work, and Metorite
holds the state (D118).

## What it holds

| File | What it holds |
|---|---|
| `index.html` | The plan page. It holds the evaluation, the full CRM map, the journey-log design, the screen mockups, the ladder and the owner decisions Q1 to Q10. Open it in a browser. |
| `evidence.md` | The evidence behind the page. Reports 1 to 3 read the code at `717e2735` and give a file and a line for each claim. Report 4 is the live walk on production on 2026-12-10. |
| `funnel-drop-off.png` | A mockup of the Funnel screen. The numbers are made up. |
| `journey-flow-cumulative.png` | A mockup of the journey strip, the flow chart and the cumulative flow chart. The numbers are made up. |

## The decisions it records

- **2026-12-09:** the owner approved the ladder and Q1 to Q7, each with
  option A, on task 2733.
- **2026-12-10:** the owner approved Q8 A and Q9 A in chat. For Q10, the owner
  said that the Fracktal Works team works in Metorite.

## Two corrections that the live walk made

1. Fracktal's CRM has been Native since a one-off Zoho import on 2026-10-11.
   The first version of the page put the Zoho switch for Fracktal in the
   future. Rung 1 now reads the Zoho history back into the Native CRM
   (task 5884).
2. The page was a local preview at first, under the gitignored folder
   `workbench/control_plane/ux-shots/`. On 2026-12-10 the owner asked us to
   commit the plan and list it. So it moved here.

## What stays off the repository

The live captures of 2026-12-10 show real customer names, emails and phone
numbers. They stay on the owner's PC. `evidence.md` report 4 gives each
finding in words and in counts.
