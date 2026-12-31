---
slug: studio-app
version: 10
title: Build a Studio app outside Metorite
summary: The rules for a coding agent that builds a Studio app in a folder, outside Metorite. It is the AGENTS.md of the Studio app kit.
audience: agent
---

# Rules for a Studio app folder

This folder is one Metorite Studio app. You edit it with a coding agent, such as Claude Code or Antigravity. You push it to Studio as a private draft. A push never publishes. A member of the organization opens the draft in Studio and publishes it there. When you have the tool `studio_publish`, the member can also ask you to publish.

Get this kit as a zip: open the app in the Studio IDE and click **Build outside Studio**. The same text is the playbook topic `studio-app`.

## Code first

1. Every screen of the app is code: a board, a table, a form, a dashboard, a calculator, a 3D view. Write each screen in `pages/<name>/index.tsx`, on the UI kit.
2. Declare the data in the JSON files: each object in `data/<object>.json`, and its actions beside it.
3. Show each screen through a code view in `app.json`: `{"id": "main", "block": "code", "screen": "<name>"}`. The name is lower case: letters, digits, `-` and `_`.
4. A page of ready blocks (`pages/<name>.page.json`) is only for a quick start that the member asks for.

## No ceiling

The kit is where you start. It is not a limit. When the app needs a part that the kit does not have, write the layout or the component yourself. Use Tailwind and the libraries below. Any app that these libraries can make is in scope. Examples are a 3D viewer of a part, a spreadsheet import, a cost calculator and a planner with drag and drop.

## The folder

Each part of the app has its own path. `studio_check` names in `other_paths` each path that is not a part of the app. Of the other paths, Studio takes only `.ts` and `.tsx` files, and its validator does not read them. A helper or a test, such as `pages/quotes/quote.ts`, is in `other_paths`. The screen compile still reads a helper that the screen imports.

| Path | What it holds | Schema |
|---|---|---|
| `app.json` | The app: its id, name, purpose, team, roles, connections, nav, shell and `contributes`, and the version of the Studio contract (`studio`). Also each view and action that reads no single object, such as the code view. A table, board, calendar, tree, detail or form view here names its `object`. A form of a logic action names none | `schemas/app.schema.json` |
| `data/<object>.json` | One object: its fields and its record, with the views and the actions that read only that object. A table, board, calendar, tree, detail or form view in this file shows this object. A chart or a stat names its `source` | `schemas/data.schema.json` |
| `pages/<name>/index.tsx` | One screen. Its default export is the screen. More code files of the same screen sit beside it, such as `pages/<name>/parts.tsx` | `types/ui-kit.d.ts`, `types/cc.d.ts` |
| `pages/<name>.page.json` | One page of ready blocks: its header, tabs, sections and cells | `schemas/page.schema.json` |
| `logic/*` | The logic modules. They run only in the sandbox of Metorite | None yet |
| `workflows/<name>.json` | One workflow | `schemas/workflow.schema.json` |
| `skill/SKILL.md` | The skill of the app, for the assistant | None. See below |
| `skill/skill.json` | The other fields of the skill, when it has some | None. See below |
| `AGENTS.md` | This file | None |

The schemas come from the live manifest schema of Studio, the one that the tool `studio_describe` serves. When the two differ, the live schema wins. Do not add a key that a schema does not name. Do not put sample rows in the folder. Studio makes the sample rows.

`skill/SKILL.md` starts with front matter between two `---` lines. The front matter holds `name` and `description`, each a JSON string. The join ignores `name`, and takes the name from `app.json`. The text after the front matter is the instructions of the skill.

`skill/skill.json` is one JSON object, and each key is optional:

```json
{
  "actions": ["object:visit.create", "close_visit"],
  "cards": ["main"],
  "knowledge": ["A short fact"],
  "examples": [{"prompt": "Close the visit", "action": "close_visit", "args": {}}]
}
```

An action is an action id, or `object:<name>.<op>` of a declared object. A card is a view id. Each example needs a `prompt`.

Studio stores a screen at `screens/<name>/index.tsx`, and its IDE and its assistant use that path. The folder shows the same file under `pages/`. Do not make a `screens/` or a `modules/` folder here. `studio_check` and `studio_push` refuse them.

## A screen

1. A screen is the default export of `pages/<name>/index.tsx`: `export default function Screen({ door }: { door: StudioDataDoor })`.
2. A screen compiles with only the files of its own folder. A relative import resolves to a `.tsx` or `.ts` file in `pages/<name>/`. It also resolves to a subfolder that holds `index.tsx` or `index.ts`.
3. An import of a `.json` or `.css` file, of `logic/*`, or of a file outside the folder fails the compile. Put only code files in a screen folder. Put a shared helper in each folder that needs it.
4. Studio compiles the source in the browser of each viewer. Send source only, never a bundle.

## The libraries

<!-- studio-kit:libraries -->

`kit.json` holds the contract of your organization. When `codeFirst` is `false`, Studio does not take these libraries yet: `npm run check` and `studio_check` refuse each library import, with the words of Studio. Then a screen imports only React, the UI kit and its own files. It also gets CSS only for the classes that the UI kit uses.

## The UI kit

Import each part from `@cc/ui/blocks`. Never write your own button, input, table, dialog or tab control.

- **The app frame:** `AppShell` (the left rail of pages), `PageHeader`, `StatTile`, `EmptyState`, `FileDrop`.
- **The work patterns:** `KanbanBoard`, `RecordPanel`, `ViewSwitcher`, `FilterBar`, `CalendarMonth`, `Timeline`, `Stepper`.
- **The charts:** `BarChartCard`, `LineChartCard`, `AreaChartCard`, `DonutChartCard`, and `chartTheme` for a chart of your own.
- **The controls:** `Button`, `Input`, `Textarea`, `Checkbox`, `Select`, `Switch`, `Label`, `Icon`, and the hook `useToast`.
- **The parts:** `Card`, `Table`, `DataTable`, `Dialog`, `Sheet`, `Tabs`, `Badge`, `Separator`, `Alert`, `Progress`, `Skeleton`, `Avatar`, `DropdownMenu`, `Tooltip`, and `OverflowTip` for text that the page can cut.
- **The quick data views:** `StudioTable`, `StudioBoard`, `StudioForm`, `StudioDetail`, `StudioStat`, and `StudioBlockState` for the loading, empty and error states of a block. In a screen, `StudioTable` and `StudioBoard` only show rows.

`types/ui-kit.d.ts` holds the props of each part.

## The house pattern

1. An app with more than one page uses `AppShell`, the left rail of pages.
2. Work that moves through stages is a `KanbanBoard`.
3. A record opens in a `RecordPanel`.
4. Table, board and calendar views switch with `ViewSwitcher`, and `FilterBar` filters them.
5. A KPI is a `StatTile`. A list is a `DataTable`. A view has ONE search box: the `FilterBar` search, or `filterable` on a `DataTable` that stands alone.
6. A chart is `BarChartCard`, `LineChartCard`, `AreaChartCard` or `DonutChartCard`. For another chart, import `recharts` and take the colours from `chartTheme()`.
7. Dates use `CalendarMonth`. A list with no rows shows an `EmptyState`.

## The design bar

1. Metorite has one look. Each app shows in it, so your screen must look like the screens around it.
2. Style with Tailwind. Take each colour from a token class, such as `bg-card`, `text-muted-foreground`, `border-border` or `bg-primary/10`. Never write a colour value, such as a hex value, `rgb()` or a colour in `style`. For a canvas, read the tokens with `getComputedStyle`.
3. Make no palette, font or control style of your own.
4. Take each icon through the kit `Icon`, with a Lucide name: `<Icon name="Plus" />`. Never import an icon package.
5. Give each view one main action: a `Button` with the variant `primary`. Give each control a real label.
6. Look at your screen in four contexts: light mode, compact density, a changed accent colour, and beside its neighbour screen.
7. On SVG, token classes work, such as `fill-primary/20`, `stroke-primary` and `fill-current`. A palette class such as `fill-sky-500` makes no CSS. Write each class as whole text, because a class built from parts gets no CSS.

## The door

1. Data comes only through the door. Use the prop `door`, whose type `StudioDataDoor` is in `types/ui-kit.d.ts`. Its `read` gives the rows, and throws when the read fails. Its `run` gives `{ok, message, data}`, so check `ok`. `window.cc.door` is the raw bridge under it, and `types/cc.d.ts` types its answers as `unknown`.
2. Never call `fetch`, `XMLHttpRequest`, a WebSocket or any other network call. The frame has no network.
3. A read names an action of the grammar `object:<name>.list` or `object:<name>.get`: `door.read({action: "object:visit.list"})`.
4. A write waits for the viewer to approve it. Send the record in `data`: `door.run("object:visit.create", {data: {...}})`, `door.run("object:visit.update", {id, data: {...}})` and `door.run("object:visit.delete", {id})`. Read the rows again after a write.
5. Put no token, key, password or database address in any file.
6. For a local preview, use `mock/door.ts` with the rows in `samples/`. Pass it `kit.json`: `installMockDoor({visit: rows}, globalThis, kit)`. Then it takes the writes that the real door of your organization takes. The mock door answers in memory only. A file in `pages/` must not import it. `studio_check` refuses the import, also in a test. Test your logic without a door.
7. A `file` field holds `{id}`, the id of a stored file. Never put a `File` in the args of `door.run`.

### Read from a connected server

An app can read from an MCP server that the company added under Integrations, when the organization can use it. It reads only. A tool that changes data is refused.

1. Name the server and each tool in `app.json`. Here `erp` is the name of the server under Integrations:
   `"connections": [{"name": "mcp:erp", "as": "org"}], "actions": [{"id": "read_molds", "uses": "mcp:erp.list_molds"}]`
2. Read it with the name of the tool: `const [answer] = await door.read({action: "mcp:erp.list_molds", args: {status: "active"}})`.
3. The answer is one row: `{result: {content, structured}, truncated}`. Take the data from `result.structured`. When it is null, read the text in `result.content`. When `truncated` is true, say on the screen that the list is cut.
4. `door.read` throws when the read cannot run. Show `err.message` as it is, with a "Try again" button. Never show an empty list for a failed read. The message says what to do: ask an admin to approve the account, or wait because too many people read at once.
5. Read once when the screen opens, and again when the member asks. Never read in a loop, because the server allows a few reads a minute.
6. Never ask for a key, and put no key in the app. Metorite adds the account of the company. The app never sees it.
7. After the publish, an admin approves which account the app uses, on the Approvals page of Studio. The owner of the app cannot approve it. Each viewer also needs the right to use the connection.
8. The mock door has no connected server. Keep the code that shapes the answer apart, and test it with a sample answer.

## Sensitive fields

Each field is in `data/<object>.json`, with the `access` of its object. Studio refuses `sensitivity` when the organization cannot use it yet. Then remove it, and say so to the member.

<!-- studio-kit:sensitive-fields -->

## The guardrails

Studio holds each app to the guardrails of the sandbox. The full table is section 19.10 of the AI Studio spec. These rules bind your code most:

- **Rule 8.** Code reads and writes with the rights of the viewer, never of the author.
- **Rule 11.** AI output on a restricted field is always a suggestion that a person accepts. It never writes to a record by itself, and it never prescribes.
- **Rule 14.** Host functions are the only way out. A screen calls the `window.cc` bridge, and server code calls the door client. No token, key or database link enters the code.
- **Rule 15.** The server stores the source of a screen, and never a bundle that a browser sent. Each viewer compiles the approved source. So send source only.
- **Rule 18.** Member code runs only in the off-box sandbox (server code) or in the viewer's browser (screens).

The other rules of the table bind too. Each version obeys the limits of the table: a version holds at most 5 MiB of source in at most 2,000 files. Its manifest holds at most 1 MiB. Each failure gives one code from a fixed set, with one sentence.

## The examples

`examples/` holds full apps, each one a folder of this shape. Each one passes `studio_check` when `codeFirst` is `true`. The field visits example imports `date-fns`, so the check refuses it when `codeFirst` is `false`. To start from one, copy its files to the root of this folder, and change the `id` and the `name` in `app.json`.

`quote-builder` and `leave-planner` are reference apps: the same files that a member installs from the gallery of Studio. Copy their habits:

1. Keep the logic in a plain file of the screen folder, such as `pages/quotes/quote.ts`, with no import. The screen only draws it.
2. Put the tests of that logic in `pages/<name>/tests/*.test.ts`. A test file imports no test library. Its default export takes `{ test, expect }`. `npm test` gives `expect` two checks, `toBe` and `toEqual`.
3. Save in one write. The member approves each screen write on its own card. So send a record and its lines in one `door.run`.
4. `Dialog` and `useToast` work in a screen. The frame of a screen is as tall as its content, up to 2000 px. So on a long screen, a dialog or a toast can draw out of sight. There, show the form and the result in the page.
5. With no records yet, show sample records marked "Sample". Keep them in a file of the screen, and never write one to the store.

## Check your work

1. Run `npm install`, then `npm run check`. It compiles each screen as Studio does, with the same import list, then it checks the types of each screen. Each problem prints as `file:line:column message`. The compile runs first, so a refused import shows the words of Studio.
2. Check each JSON file against its schema.
3. Run `npm test`. It runs each file `pages/<name>/tests/*.test.ts`. Studio keeps these files, and does not run them.
4. Read the line `Code size` of `npm run check`. Studio counts each `.ts` and `.tsx` file, also the tests of a page, with `logic/`, `AGENTS.md` and `listing.json`. It counts them as JSON text, so a quote or a new line takes two bytes. It does not count `app.json`, `data/`, `workflows/`, `skill/` and `pages/<name>.page.json` there, because the manifest has its own limit. Over a limit, `studio_check` and `studio_push` say `limit_exceeded`, with the size, the limit and the largest files.
5. Save each file as UTF-8 with no byte order mark. In a code file, Studio refuses a character that no person sees, such as U+FEFF. `studio_check` then names the file and the line. Write it as an escape, `\uFEFF`, when your code needs it.

## Plug it in

The Metorite MCP server gives these tools for this folder. Send only the paths of the folder table, not the files of this kit. One call holds at most 1 MiB.

For a larger folder, first call `studio_push` with each JSON file of the folder table and `skill/`, because `app.json` may list them. Then push the code files under `pages/` in parts, each with `package_id` and the newest `tree_sha` as `base`. Leave `logic/` out, because a push cannot add or change a logic file. After that, call `studio_check` with `package_id`, and send `files` as `{}` when nothing changed since the last push.

1. Call `studio_check` with the whole folder. It joins the files and runs the validator of Studio. It also checks the imports of each screen. Each problem names its file and its line. Fix each one, then check again.
2. Call `studio_push` with `new_name`, the whole folder and a new `idempotency_key`. Send a new key for each push, and the same key again only when you send the same push again. It saves a new private draft and gives back `package_id`, `tree_sha` and `studio_url`. To change the draft later, call `studio_pull` for its `tree_sha`, then call `studio_push` with `package_id`, `base` and the changed files.
3. Give the member `studio_url`. The member opens the draft in Studio, looks at each screen, and publishes the app there. Then the member installs it or shares it. When the member asks you to publish and you have `studio_publish`, call it with `package_id` and the newest `tree_sha`. First run `npm run check`, because Metorite has no compiler for the screens. Never publish when the member did not ask.
4. Coming: an upload of this folder as a zip in Studio, with **Upload an app folder**.
