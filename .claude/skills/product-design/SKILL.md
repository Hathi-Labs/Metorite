---
name: product-design
description: >
  Design a Metorite screen, flow, report, dashboard or mock BEFORE anybody
  builds it. Use this skill first whenever somebody asks to design, redesign or
  improve a screen, asks for a mock, a report, a dashboard, a chart or an empty
  state, or says "make it better", "can be better", "cohesive", "intuitive",
  "UI/UX", "how should this look", "show me the screens". Use it before
  ws-implementer starts a slice that adds or reshapes a surface. It gives the
  order of work: look at the live screen, name the question, lead with the
  answer, compare structures, mock with real data, look, repair, show. It names
  the other design skills and says when each one applies.
---

# Product design: the answer first, on top of what exists

The owner refused a report mock on 2026-12-30. It was tidy, it used the right
colours, and it passed each lint. It was still wrong. It was a flat list, and it
did not start from the reports that the app already had. No checker finds that.
This skill holds the work that comes before the first line of markup.

**`DESIGN_SYSTEM.md` and an ACTIVE spec win over this skill.** When a rule here disagrees with a
decision in the owning spec, follow the spec. If you think that the spec is
wrong, show the owner a mock and ask. Change the spec in the same pull request
as the build.

## Which skill does what

| Question | Skill or file |
|---|---|
| What must this screen say, and in what shape? | **This skill** |
| Which chart, or no chart? | `references/reports-and-charts.md` |
| Does the control behave well? | `references/interaction-rules.md` |
| Which token, control or shared part? | `workbench/control_plane/DESIGN_SYSTEM.md` |
| What did we build, and does it hold in each context? | `visual-review` |
| Which rank does this fault have? | `workbench/control_plane/UX_RUBRIC.md` |
| A deep check against the Apple guidelines | `apple-design` |
| A page outside the product, such as a landing page | `frontend-design` |

A built-in `dataviz` skill can exist in your session. Use its method when it
does. Our tokens replace its palette.

## The order of work

### 1. Look at the live screen first

Open the surface that exists today, in a running app with data in it. Capture
it. Then capture the surface that the member reaches it from. Read the owning
spec, and list what is already decided or refused there.

Write three lines before you design:
- **What it has.** Name the parts, the templates and the shared components.
- **What it says today.** Read the top of the capture aloud, as a member would.
- **What is wrong.** Name the reader's question that it does not answer.

**Extend what exists.** A new list beside a working system is the most common
failure. If your design does not name the part that it extends, go back.

### 2. Name the reader and the one question

Write it in one line: *"A project owner opens this on Monday, and asks: will
the café open on time?"* Each block on the screen must answer that question, or
help the reader act on the answer. Cut the other blocks, or fold them.

Two readers with two questions need two screens. A client update and a status
report show the same facts. They are not one page with a switch.

### 3. Put the answer in words, at the top

The first thing on the screen is a sentence that a person could say. "2 of 4
projects need attention." A row of number tiles is not an answer, because the
reader must do the work.

**Code must be able to write the sentence.** Write the rule that makes it, and
use the names as the member typed them. If only a model or a designer could
write it, it is not a headline. Then write the sentence for the calm case, for
no data, and for ten problems.

### 4. Compare three structures

Sketch three structures in a few lines of text each. They differ in what
carries the page: a timeline, a ranked list, a sentence, a table, a before and
after. They never differ in colour or typeface, because `DESIGN_SYSTEM.md` §0
owns those.

Choose one, and say in one line why it wins. If all three are lists of cards,
you have one structure. Try again.

### 5. Spend the boldness in one place

One element carries the page and is worth a second look. All other parts stay
quiet. Use one visual grammar for one thing. If a diamond is a milestone on one
screen, it is a diamond on each screen, with the same state colours.

A box is not a default. Use space first to separate parts. `DESIGN_SYSTEM.md`
§1 says when a card, a fill or a line is right.

### 6. Mock it in the real frame, with real data

Make one HTML file with the real tokens from `globals.css`, inside the real app
frame. Make it clickable. Put it in `workbench/control_plane/ux-shots/<name>/`,
and mark it MOCK. Copy `scripts/shot.cjs` of this skill beside it. The
mock opens a screen by its hash, and dark mode by `?dark`. Git ignores
that folder, so attach the pictures to the task.

- **Show the whole path.** Create, read, share, and read on a phone.
- **Use the seeded sample company.** Names, dates and counts must agree on all
  screens. Add up each total.
- **Show only what the data can give.** For each part, name the field or the
  event that fills it. Say which parts need new data.
- **Include one hard case:** a long name, a crowded row or two marks on one day.

### 7. Look at each picture, and repair it

Take light, dark and 390 px pictures of each screen. Open every one of them.
The first version always has faults. Read `references/look-pass.md`, and repair
before you show anything.

### 8. Show it with a decision

Give the owner the pictures, the one idea, what changes from today, and one
question. Say what you left out. Put the approved mock in the task, so that the
builder builds the picture and not a memory of it.

## Stop and go back when

- You did not open the live screen.
- The top of the page has no answer in it.
- Each block has the same size and the same border.
- The mock shows a fact that no field holds.
- A phone gets a small copy of the desktop chart.
- You can swap the product name, and the page still fits any company.
