# The change log of projects and tasks: the intent page (2026-12)

**What a person gets.** A person opens a project and reads who made it, who leads it and what changed. When something is deleted, an admin can still find it and read who deleted it. When a task looks wrong, the person who runs the database can see how it was saved.

**Owner.** Owner ask and approval, 2026-12-29, in chat. Epic 7162. The contract is `project-docs/specs/project_management_app.md` §3.8a, with decision D288.

## The owner's words

```text
we should log who created the project, made changes to the project, etc., as well
as the individual tasks in the project

This log has to be saved somewhere for us to later debug how projets/tasks was
saved

approve the change log plan
```

## What the owner approved

| Question | The choice |
|---|---|
| How long does an entry stay? | One year, with the text of deleted tasks |
| Who can look up deleted work? | An admin of the organization, for shared projects |
| What about private tasks? | They are logged, and no admin and no other member ever sees them |

There is no mock. The owner sees the screens of LOG-1 and LOG-7 before they go live.
