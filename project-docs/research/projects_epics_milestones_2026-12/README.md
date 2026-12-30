# Milestones: the intent page (2026-12)

**What a person gets.** A person groups several tasks into one result, called a milestone, and can give it a date. The Plan tab shows each milestone, how far it is, and in one line what puts its date at risk. The person can make one in the app, or tell Mira and press one button.

**Owner.** Owner ask and approval, 2026-12-29. Epic 7172. The contract is `project-docs/specs/project_management_app.md` §13.10, with decision D285.

**One word.** People see Goal, Milestone and Task, and never "epic". A milestone is the Epic-type task that exists today. "Epic" stays in the code and the specs. The folder keeps its first name, so that old links work.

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

In my opinion, we can probably drop the terminology of epics and just call it
milestones. Does that make sense?

Yes, use only milestones, and update the mock first
```

The owner then chose "Approve the milestone screens" on task 7166.

## The files

| File | What it is |
|---|---|
| `milestones_only.html` | The clickable mock that the owner approved. Open it in a browser. It needs no server, and its people and tasks are invented |
| `milestones_only_check.cjs` | It clicks through the mock: `node milestones_only_check.cjs <folder for the captures>` |

An older mock had two words, epic and milestone. It left the folder, and the history of PR 5385 holds it.

## What the mock shows that the product does not copy

- **The buttons above the screen.** They move the reader between the parts of the mock. The product has no such row.
- **The answers of Mira.** The mock plays one written talk. The product answers from the real project of the member.
- **The dates.** The mock compares dates in the browser. In the product, the server computes each state and each count.
- **The Suggest buttons.** They are not in a slice. Mira does that work.
- **The errors.** The mock shows few of them. §13.10 states the refusals and their words.
