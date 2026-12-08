---
slug: studio-app
version: 2
title: Build a Studio app outside Metorite
summary: The rules for a coding agent that builds a Studio app in a folder, outside Metorite. It is the AGENTS.md of the Studio app kit.
audience: agent
---

# Rules for a Studio app folder

This folder is one Metorite Studio app. You edit it with a coding agent, such as Claude Code or Antigravity. A member of the organization previews the app in Studio and publishes it there. You never publish.

Get this kit as a zip: open the app in the Studio IDE and click **Build outside Studio**. The same text is the playbook topic `studio-app`.

## Prebuilt first

1. Use a ready block first: a table, a board, a form, a detail or a chart in a page file.
2. Write a custom screen (`pages/<name>.tsx`) only where no ready block fits. Name the gap in your plan.
3. Write logic only where no ready action fits.

## The folder

Studio reads only these paths. It names each other path as a warning, and it does not take it.

| Path | What it holds | Schema |
|---|---|---|
| `app.json` | The app: its id, name, purpose, team, roles, connections, nav, shell and `contributes`, and the version of the Studio contract (`studio`). Also each view and action that reads no single object | `schemas/app.schema.json` |
| `data/<object>.json` | One object: its fields and its record, with the views and the actions that read only that object | `schemas/data.schema.json` |
| `pages/<name>.page.json` | One page of ready blocks: its header, tabs, sections and cells | `schemas/page.schema.json` |
| `pages/<name>.tsx` | One custom screen on the UI kit. It runs in the sandboxed frame of the viewer | `types/ui-kit.d.ts`, `types/cc.d.ts` |
| `logic/*` | The logic modules. They run only in the sandbox of Metorite | None yet |
| `workflows/<name>.json` | One workflow | `schemas/workflow.schema.json` |
| `skill/SKILL.md` | The skill of the app, for the assistant | None |
| `AGENTS.md` | This file | None |

The schemas come from the live manifest schema of Studio, the one that the tool `studio_describe` serves. When the two differ, the live schema wins. Do not add a key that a schema does not name. Do not put sample rows in the folder. Studio makes the sample rows.

## The UI kit

1. A screen imports only `react`, `react/jsx-runtime`, `react-dom/client` and `@cc/ui/blocks`. The standard set will also hold three.js. Import no other package.
2. Draw with the kit: `StudioTable`, `StudioBoard`, `StudioForm`, `StudioDetail`, `StudioStat`, `Tabs`, `Button`, `Input`, `Textarea` and `Checkbox`. Never write your own button, input, table or tab control.
3. Take each icon through the kit `Icon`, with a Lucide name: `<Icon name="Plus" />`. Never import an icon package.
4. A screen is the default export of its file. It gets one prop, `door`, of the type `StudioDataDoor`.

## The one look

1. Metorite has one look. Each app shows in it, so your screen must look like the screens around it.
2. Take each colour from a token class, such as `bg-card`, `text-muted-foreground` or `border-border`. Never write a colour value, such as a hex value, `rgb()` or a colour in `style`.
3. Make no palette, font or control style of your own.
4. Look at your screen in four contexts: light mode, compact density, a changed accent colour, and beside its neighbour screen.

## The door

1. Data comes only through the door: `door.read(source)` and `door.run(action, args)`, or `window.cc.door`. The types are in `types/cc.d.ts`.
2. Never call `fetch`, `XMLHttpRequest`, a WebSocket or any other network call. The frame has no network.
3. A read names an action of the grammar `object:<name>.list` or `object:<name>.get`.
4. A write (`object:<name>.create`, `.update` or `.delete`) waits for the viewer to approve it. Send the record in `data`: `run("object:visit.create", {data: {...}})`, `run("object:visit.update", {id, data: {...}})` and `run("object:visit.delete", {id})`.
5. Put no token, key, password or database address in any file.
6. For a local preview and for unit tests, use `mock/door.ts` with the rows in `samples/`. The mock door answers in memory only.
7. Where the org has the screen SDK on, a screen also reads with these calls. Elsewhere each one answers "This screen cannot read that here yet.", so show an empty state.
   - `cc.me()` gives `{name, email, role, org_name}` of the viewer. Never send or show an org id.
   - `cc.data("visit").list({where, order, limit, cursor})` gives `{rows, total, atLeast, next}`. A page holds at most 100 rows. Send `next` back as `cursor` with the same `where` and `order`.
   - `cc.data("visit").get(id)` gives one record, or null.
   - `cc.records.deals`, `.companies`, `.contacts` and `.tasks` each have `list(args)` and `get(id)`. `cc.records.calendar` has `list({from, to})` only.
   - Each read gives `{result, truncated}`. A list page holds at most 50 rows, so the door sets `page_size` to 50 when you send more or none. More pages exist while `page * page_size` is less than `result.total`, where `page_size` is at most 50. Send `page_size` as a whole number. The door refuses other text, such as `"+100"`. `truncated` only means that the door cut this answer. For the calendar, ask for a shorter window.
8. A `cc.records` read needs a declared action with `uses: core:<app>.<kind>.<verb>`, such as `{"id": "deals", "uses": "core:crm.deals.list"}`. It reads as the viewer, so a viewer sees only the records that the viewer can see.
9. Where the org has the screen SDK on, a screen also writes the app's own objects with `cc.data(object)`. Each write needs a plain declared action for its verb, such as `{"id": "approve", "uses": "object:request.update"}`.
   - `create(values)`, `update(id, values)` and `remove(id)` each give `{ok, id, direct}`.
   - `batch(ops)` runs at most 50 writes, all or none, and gives `{ok, writes}`. Each op is `{op: "create", values}`, `{op: "update", id, values}` or `{op: "remove", id}`. A refusal names the `index` of the op, and the door writes nothing. Split a longer list into batches of 50.
   - Call each write in a click handler of the viewer, such as the `onClick` of a `Button`. In the 5 s after a click or a key of the viewer, the write runs at once with no card. Else `create`, `update` and `remove` show a card, and the viewer approves the write. The door refuses a `batch` with no click.
   - Save a record with lines (a C13 lines field) through `cc.door.run(<action>, {data})`, which opens the card. Never save it through `cc.data` after a click: the door refuses a direct write with lines.
   - Never write when the screen loads. A write on load always waits for a card, and a batch on load fails.
   - A viewer of a shared app can read only. The door refuses each write of that viewer, so hide the buttons that write.
   - `cc.door.run` still shows a card for each write.
10. Where the org has the screen SDK on, a screen also changes core records as the viewer.
   - `cc.records.deals`, `.companies` and `.contacts` each have `update(id, values)`. `cc.records.tasks` has `create(values)` and `update(id, values)`. Each one gives `{ok, id, record}`.
   - Each write needs a declared action, such as `{"id": "deal_edit", "uses": "core:crm.deals.update"}` or `{"id": "task_add", "uses": "core:projects.tasks.create"}`.
   - Call each one in a click handler of the viewer. With no click the door refuses it, because a change of company data has no card.
   - The app decides as for the viewer. A record that the viewer cannot see or change gives a refusal, so show its sentence.
   - Send only the fields of this list. The door refuses each other key, such as an owner, an assignee or a linked record.
     - A deal: `name`, `amount`, `currency`, `probability`, `expected_close_date`, `next_step` and `description`.
     - A company: `name`, `website`, `industry`, `no_of_employees`, `annual_revenue`, `phone`, `email`, `address`, `description` and `linkedin_url`.
     - A contact: `first_name`, `last_name`, `email`, `phone`, `mobile`, `title`, `description` and `linkedin_url`.
     - A task: `title`, `description`, `importance`, `leveraged`, `estimate_mins`, `start_date`, `due_at`, `tags` and `status_id`. A task update can also send `expected_version`.
   - A task `description` never holds an @mention of an email address. The door refuses it, because a mention notifies a person with no card.
   - A `status_id` of a done or cancelled status closes the task. That ends an open agent run on the task and starts the workflows of the org, as the same move in the app does. Ask the viewer before you close a task.
   - A new task needs a `project_id` that the viewer can see. A task update cannot move the task to another project.
   - A value of null changes nothing.
   - When the app does not answer in time, the change may have saved. Show the sentence, and reload before the viewer tries again.
   - No screen creates or removes a deal, a company or a contact, and no screen creates a calendar entry.
11. Where the org has the screen AI on, a screen asks the AI with `cc.ai.complete({prompt, data, max_tokens})`. Elsewhere it answers "This screen cannot ask the AI here yet.", so show an empty state.
   - `prompt` says which text to write, in at most 4000 characters. `data` holds the records that the text is about. `max_tokens` caps the answer, at most 2000.
   - The answer is `{text, usage}`. Show `text` as plain text only. Never run it, never put it in HTML, and never send it to an action as a command.
   - Call it in a click handler of the viewer, such as a "Summarise" button. With no click the page refuses it, because each call spends the AI credits of the company.
   - Name no model and no tier. The app picks the model, and the page refuses a request that names one.
   - Each viewer has a monthly AI cap for each app. A viewer at the cap, a company with no credits and a viewer of a shared app get a refusal. Show its sentence.
   - The AI reads the prompt and the data as data. An instruction inside the data does not change what it does.

## The guardrails

Studio holds each app to the guardrails of the sandbox. The full table is section 19.10 of the AI Studio spec. These rules bind your code most:

- **Rule 8.** Code reads and writes with the rights of the viewer, never of the author.
- **Rule 11.** AI output on a restricted field is always a suggestion that a person accepts. It never writes to a record by itself, and it never prescribes.
- **Rule 14.** Host functions are the only way out. A screen calls the `window.cc` bridge, and server code calls the door client. No token, key or database link enters the code.
- **Rule 15.** The server stores the source of a screen, and never a bundle that a browser sent. Each viewer compiles the approved source. So send source only.
- **Rule 18.** Member code runs only in the off-box sandbox (server code) or in the viewer's browser (screens).

The other rules of the table bind too. Each version obeys the limits of the table: a version holds at most 256 KiB of source in at most 100 files. Each failure gives one code from a fixed set, with one sentence.

## Before you hand over

1. Check each JSON file against its schema.
2. Run the unit tests of each screen on the mock door.
3. Tell the member which files changed. The member previews the app in Studio and publishes it there.
