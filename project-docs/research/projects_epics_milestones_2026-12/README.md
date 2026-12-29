# Epics and milestones: the intent page (2026-12)

**What a person gets.** A person groups several tasks into one result, called an epic. A person sets a date that chosen work must meet, called a milestone. The Plan tab shows both, and says in one line what puts a date at risk. The person can make both in the app, or tell Mira and press one button.

**Owner.** Owner ask and approval, 2026-12-29, in chat. Epic 7172. The contract is `project-docs/specs/project_management_app.md` §13.10, with decision D285.

## On hold: one word, "milestone" (2026-12-29)

The owner decided on 2026-12-29: "Yes, use only milestones, and update the mock
first". People see the words Goal, Milestone and Task, and never "epic".

- `milestones_only.html` is the new mock. The owner has not approved it yet.
- `milestones_only_check.cjs` clicks through it: `node milestones_only_check.cjs <folder for the captures>`.
- `index.html` is the older mock, with two words. Do not build from it.

After the approval, rewrite `project_management_app.md` section 13.10, D285 and
the EM tasks to one word. A milestone is then the existing Epic-type task with
its outcome, its checks and an optional due date. A separate milestone table is
probably not necessary. Section 13.10.3 also gains this rule: a milestone is a
result that gets finished, and a subproject is a separate area with its own
people or steps.

## The owner's words

```text
is there any way to specify milestones or epics and things like that in the
current project management system? I might want to group multiple tasks into one
particular milestone or epic that needs to be executed on and met.

is there proper UI/UX for setting up epics and milestones? Can we do this from
the chat? Please ensure that everything is proper and easy to understand because
I think it's a little confusing at the moment. The chat should allow us and help
us to set things up properly.

Approve the epics and milestones flow, write the spec and tasks. Ensure that it
fits into the cohesive whole from a philosophy and UI/UX point of view and can
also be orchestrated and set up via the Mira Chat.
```

## The files

| File | What it is |
|---|---|
| `index.html` | The clickable mock that the owner approved. Open it in a browser. It needs no server, and its people and tasks are invented |

## What the mock shows that the product does not copy

- **The buttons above the screen.** They move the reader between the five parts of the mock. The product has no such row.
- **The answers of Mira.** The mock plays one written talk. The product answers from the real project of the member.
- **The dates.** The mock compares dates in the browser. In the product, the server computes each state and each count.
- **The Milestone field in New epic.** It comes with the milestones (EM-7), not with the first step.
- **The Suggest buttons.** They are not in a slice. Mira does that work.
- **The errors.** The mock shows few of them. §13.10 states the refusals and their words.
