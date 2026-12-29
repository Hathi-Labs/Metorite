# Operator Console — design contract

This file tells an agent how to draw this app. Read it before you change a
surface. `src/app/globals.css` is the code of record. This file explains it.

## 1. Why this app has its own design system

**D35.4 keeps the Operator Console off the customer design system.** The reason
is structural. This is a different Next.js app, and `customer_console.md` §2.4
measures the cross-import count from `control_plane` as zero.

⚠️ **The exemption is a boundary, not a licence to be plain.** The spec gives
the method: port the primitives as plain-CSS equivalents, or restyle. This file
records the port.

**Never import from `control_plane`.** A cross-import breaks the fence. Copy the
idea and write the CSS again.

## 2. Tokens

**Never write a colour at a call site.** Use a token. `globals.css` holds them
all.

| Group | Tokens |
|---|---|
| Surface | `--bg` `--bg-subtle` `--panel` `--panel-2` `--panel-3` |
| Line and text | `--border` `--border-strong` `--text` `--muted` `--faint` |
| Semantic hue | `--accent` `--ok` `--warn` `--danger` |
| Control | `--on` (ink on the accent) `--edge` (a border at 3 : 1) `--hover` `--scrim` |
| Fill | `--fill` `--fill-2` (a quiet control, a track) `--thumb` (the chosen part of a switch) `--line` (between two rows) |
| Depth | `--depth` (a card) `--thumb-depth` `--glass-depth` (what floats) |
| Glass | `--glass` `--glass-thick` `--glass-bar` `--glass-solid` `--glass-blur` `--wash` |
| Shape and type | `--r-sm` (a control) `--r` (an inner part) `--r-lg` (a card) `--sans` `--mono` |

**Depth, not lines (task 7053).** A card is opaque, with `--depth` and no
border. Glass is only on the menu, the top bar, a dialog, a drawer, the palette
and an open menu. `--wash` is the one gradient, on the ground behind the menu.
Reduced transparency and forced colours turn the glass and the wash off.
`ui.test.ts` and `theme.test.ts` are the fences.

**Each semantic hue carries two partners.** `--accent-soft` fills a background.
`--accent-line` draws a border. Use them instead of `rgba()`.

## 3. Two modes

The console supports a dark theme and a light theme. `src/lib/theme.ts` is the
seam. `layout.tsx` runs a boot script before the first paint.

🔴 **Dark is the default, and the default is not `prefers-color-scheme`.** No
person has looked at the light theme yet. `DESIGN_SYSTEM.md` §8 says a person
must switch the theme and look at the surface.

**To make the console follow the operating system, do this after somebody looks
at the light theme:**

```css
@media (prefers-color-scheme: light) {
  :root:not([data-theme="dark"]) { /* the light block */ }
}
```

⚠️ **Write the light palette once.** Two copies of a token set drift apart.

## 4. Tone is the one status vocabulary

`src/lib/tone.ts` decides what a state looks like. A tone is a measurement. It
answers "how broken" or "how urgent".

| Tone | Meaning |
|---|---|
| `neutral` | A fact with no judgement |
| `accent` | A state somebody chose |
| `ok` | Healthy |
| `warn` | A person must act soon |
| `danger` | Broken now, or money is lost |

A status is a shape and a word, so colour is never alone. `statusShape` in
`tone.ts` gives `ok` a circle, `warn` a diamond, `danger` a square and `off` a
hollow circle.

**Do not add a second vocabulary.** Extend `tone.ts` instead. Three vocabularies
existed before this file, and they disagreed.

⚠️ **A tone is not an identity.** Do not use a tone to say which tier or which
tag. That is a categorical hue and this app has none yet.

## 5. The shared parts

`src/app/ui/` holds them, and `ui.module.css` is their one stylesheet. The
target is `project-docs/specs/operator_console_redesign.md` §4.4.

| Part | Use |
|---|---|
| `Page` | The frame of every page: menu, top bar, data banner. `origin` is required |
| `SectionTabs`, `Tabs` | The tabs of an entry from `nav.ts`, or of one record |
| `PageHead`, `Facts` + `Fact` | The head of a record, and its strip of facts |
| `Bar`, `Filter`, `Chip` | The filters above a list, and its one main button |
| `Table`, `Row`, `Cell`, `Name`, `GroupRow` | Every list. A number uses `num` |
| `Card`, `Two`, `Pairs`, `Did`, `Figures` | The content of a record or of Money |
| `Status`, `Toned`, `Notice` | A state in one or two words, a coloured figure, a message |
| `Button`, `IconButton`, `Acts` | An act. An icon alone needs a `label` |
| `Dialog` | A form, or the confirm step of a hard act |
| `Danger` | The acts that take something away: closed, last, one line each |
| `Drawer` | One row, read or edited, while the list stays in place |
| `Field`, `SelectField`, `TextField` | One labelled control |
| `BarChart`, `Chain`, `Period` | A chart by day, a model with its backups, a date range. Only the bar of today has the full colour. A day with no record is a gap, and never a 0 |

**Rules:**

1. **Do not copy a part and do not draw a second one.** When a part is missing,
   add it to `src/app/ui/`.
2. **A page style goes in a CSS module beside the page.** `globals.css` holds
   tokens and base elements only. `ui.test.ts` checks each module.
3. **Mount a `Dialog` or a `Drawer` to open it.** Each opening then starts empty.
4. **`act.run` returns the refusal, or `null` when it worked.** Send each write
   with `send` from `src/lib/send.ts`. It never throws.
5. **A hard act names its target in `target`.** The worst acts also set `typed`.
   Never call `confirm()` or `alert()`.
6. **Use an icon from `src/lib/icons.ts` for its one act.** Do not reuse it for
   a second act.
7. **Remove words.** A label is one or two words. A `data-tip` holds at most
   ten.

## 6. Type

| Size | Use |
|---|---|
| 40px | A figure of the Usage tab |
| 32px | A money figure |
| 24px | The page title |
| 20px | A fact, and the title of a dialog |
| 16px | The title of a card, and a tab |
| 14px | Body |
| 13px | A label, a heading of a table, a note |

**Use `--mono` for a model id, a slug or a token.** These are strings a person
copies.

## 7. Rules that came from a defect

1. **Show the gap, not the tables.** Three tables that must agree cannot be
   compared by eye. Draw the join.
2. **Lead with the number the reader opened the page for.** The roster showed
   four counts and no revenue.
3. **An empty state is not a blank table.** Name what is absent, and what it costs.
4. **Relay a refusal from the Console word for word.** A paraphrase invents a
   second vocabulary.
5. **Put the logic in `src/lib/`.** This app has no React renderer in its test
   suite. Logic inside JSX has no test.
6. **The acts of a row are QUIET and equal.** They are icon buttons of one size
   in `Acts`. A destructive one is red on hover, never a filled red block. The
   confirm dialog holds the filled red button. The acts that end the access of a
   customer, or of its people, are not in a row at all. They are in `Danger`, at
   the bottom of what a person opened (task 7049). The staff list keeps its
   Deactivate icon.
7. **One filled button per page.** A filled `button` is the page-level act.
   The Models page once drew eight of them. Every card offered a filled
   accent slab beside a 28px quiet one. Measured 2026-09-21. *Advisory
   — no test counts them. `DESIGN.md` §8 is where a person checks.*
8. **One name per act.** The old Models page had four different "Add" buttons,
   and one of them added no model. *Advisory — `words.test.ts` checked the
   components that OPC-3 deleted, and it left with them.*

## 8. Before you open a pull request

**Run these commands:**

```sh
npx tsc --noEmit
npx vitest run
npm run build
```

🔴 **Then look at the surface.** No test in this app measures layout. Open the
page, switch the theme, and look at it. An agent cannot do this step.

**Check each item:**

- [ ] The page reads in the dark theme and in the light theme.
- [ ] No call site writes a colour outside `globals.css`.
- [ ] Every state chip comes from `tone.ts`.
- [ ] A long value wraps. It does not truncate a credential.
- [ ] The keyboard reaches every control, and the focus ring is visible.
- [ ] The empty state names what is absent.
- [ ] Every button in a card is the same height. Count the filled ones — one
      page-level act, and no more.
- [ ] A button says the same word as the button beside it, for the same act.

## 9. Where the data on a screen comes from

We build a screen before its backend exists. That is deliberate. It is also the
fastest way to put fiction in front of an operator.

**Four rules hold the line.**

1. **`src/lib/contract.ts` is the only shape a screen reads.** No page touches a
   Console JSON response. A late or different endpoint is one change in
   `read.ts`.
2. **`read.ts` stamps an origin on every read.** The origin travels with the
   data, so a screen cannot hold one without the other.
3. **`Page` draws the banner.** A page that drew its own banner is a page that
   can forget one. `Page` takes the origin as a required value.
4. **No file under `src/app/` may import `@/lib/sample`.**
   `source.test.ts` scans for it and fails.

**Four origins, and each says a different thing:**

| Origin | What it means | What the reader sees |
|---|---|---|
| `live` | This deployment answered | Nothing. The only silent case. |
| `sample` | Designed placeholder | A warning. None of the numbers are real. |
| `missing` | The backend is not built | What the backend still owes. |
| `error` | The Console refused | The refusal, word for word. |

**To see the sample data, set `OPERATOR_CONSOLE_SAMPLE_DATA=1`.**

🔴 **Production never sets it.** The flag is off unless a person sets it to
`1`, `true`, `yes` or `on`. The parse is strict on purpose. A loose test turns
`0` on, because `0` is a non-empty string.

⚠️ **A refusal outranks the flag.** An endpoint that answered 500 is not an
unbuilt feature. `resolve` returns `error` even in sample mode.
