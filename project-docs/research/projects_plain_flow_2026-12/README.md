# The plain flow of Projects: the intent page (2026-12)

**What a person gets.** A person writes a task, sees where it goes, and presses Enter. The task is in its project. When the app is not sure, the task waits in To sort, and one short card asks "is this right?". Nobody needs to know Getting Things Done (GTD).

**Owner.** Owner ask and approval, 2026-12-23, in chat. Epic 6575. The contract is `project-docs/specs/one_projects_app.md` §9f, with decision D274.

## The owner's words

```text
I feel like the section for my task inbox confuses people who do not have any
idea about GTD. Also, promoting tasks from the inbox to the actual projects app
also takes a lot of time. And effort unless somebody knows what they're doing
and knows about the GTD system

Philosophy should be the minimum: the fastest, easiest, low-friction workflow
possible, from capturing a task to adding it and processing it into a
particular project, and then eventually working on it and completing it.

Approve this flow, write the spec and make the build tasks
```

## The files

| File | What it is |
|---|---|
| `index.html` | The clickable mock that the owner approved. Open it in a browser. It needs no server, and its people and tasks are invented |

## What the mock shows that the product does not copy

- **The letter keys.** The mock uses E, D, L, X, U and N. The owner removed the letter keys of My Tasks on 2026-10-13, and a test holds that. The product uses Enter, Tab, the arrows, Escape and Ctrl+Z.
- **Shift+Enter.** The mock adds a line with it. The product keeps its act of today, "AI split", and a paste of several lines makes the rows.
- **The guess.** The mock matches words from a fixed list. The product ranks the real projects of the member.
- **The words of "Today's".** That switch changes the words only. The real Clarify panel asks more than the mock shows.
- **The phone.** The mock has no phone layout. §9f states one.

## What we measured first (production, counts only, 2026-12-23)

The counts cover 90 days. The sample is small, so read them as hints.

| Count | Value |
|---|---|
| Tasks that a person made by hand, subtasks left out | 396 |
| Of those, tasks with any personal list state | 108 |
| Captures that wait in an inbox now | 4 |
| Finished tasks with a personal state, and of those never clarified | 54, and 20 |

The numbers say that people mostly do not use the inbox. They do not say why. The owner's report about confused people is the reason for this work.
