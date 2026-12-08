# Studio layouts: standard page layouts by use case

**Status: DRAFT (2026-12-05, task 3312). The owner answered the three questions of §9 on 2026-11-14, and the spec is not yet ACTIVE. §8 gives these slices as BUILT: LY-0, LY-2, LY-2b, LY-4b, LY-7b, LY-7c-1, LY-7c-2, LY-8 and LY-8b. These are PARTLY BUILT: LY-3, LY-4, LY-6, LY-6b and LY-7, and §8 gives no status for LY-1, LY-5 and LY-9 to LY-15. The built UI slices are dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME`.**

Board: WS-STU, Metorite task 3312, slices 3313 to 3322. Parent spec: `ai_studio.md` (§5.5 is the app frame, D219). Research note: the lane file `studio_layouts.md` of 2026-11-14. This spec holds the result, and the note is not a source of record.

**LY-5a status (task 3318, 2026-12-04).** BUILT: the optional `steps` key of a form view, with its validator and the TS twin (§6.1). No renderer draws it. LY-5b and LY-5c are not built.

**§11 status.** §11, the look of an app (LOOK-0, task 3358), is added on 2026-11-26. The owner answered its three questions on 2026-11-15 (§11.8). LOOK-2 slice 1 is BUILT, dark (task 3362, PR 2401): the icon on a stat view. LOOK-2b is BUILT, dark (task 3387, PR 2412): the stat target as a progress bar. LOOK-2c is BUILT, dark (task 3388): the card list and its cover. Task 4149 is BUILT, dark: a value past its target shows its true share and an "Over target by" line.

**LOOK-4 status.** LOOK-4a is BUILT (task 3365): `check_look` and its fixtures. LOOK-4b is BUILT (tasks 5073, 5152 and 5161): the browser report. LOOK-4c-1 is BUILT, dark (task 5074): the report route, the store and `studio_check_look` in the pack `studio-look`. LOOK-4c-2 is BUILT, dark (task 5183): the preview page of the owner sends the report of the first page to the gateway.

**LOOK-1 status.** LOOK-1 part 1 is BUILT, dark (task 3361, 2026-11-29). It adds `app_home` to the validator, the schema and the TS twin, and it draws the greeting, the numbers, "Needs you" and "Recent". These parts are not built yet: the fixture copy of the field-visit template and the default-first-page flag. The quick actions, "See all" and the side-by-side desktop width are not built either. Mira's word table (§7) gets one `app_home` row, because the LY-8 fence wants a row for each preset.

**Bottom line.** Studio ships 12 page presets and 2 patterns (record 360 and form wizard). A page preset is one enum value plus named regions. The author and Mira pick a preset, and the app draws it. A page with no preset keeps today's grid, so stored manifests stay valid. Build six first: table workspace, record 360, board, form wizard, work queue with approval, and dashboard. Record 360 and form wizard build as the record page and a Form mode (§6).

## 1. What exists on main (checked against origin/main, 2026-11-14)

| Part | State | Where |
|---|---|---|
| Page model (`pages`, `tabs`, `cells`, `side`, `cols`) | Built | D11a, `lib/studio/pageModel.ts`, `studio_manifest.py` |
| Page renderer | Built, preview only | D11b, `components/studio/StudioPage.tsx` |
| App page on live data | Built dark | AF-1 |
| `nav` and the rail | Built dark | AF-2a, AF-2b, `StudioAppFrame.tsx` |
| Filter bar and layout switch | Built dark | AF-4 (`StudioFilterBar.tsx`, `lib/filterModel.ts`) |
| Record page (Details, Related, Files) | Built dark | AF-5 (`StudioRecord.tsx`) |
| Dialogs to add, edit, delete | Built dark | AF-6 (`StudioFormDialog.tsx`) |
| Saved views, store only | Built dark | AF-10a |
| Page layout edit model | Built dark | AF-11a (`lib/studio/pageLayout.ts`) |
| Pages tab of the IDE | Built dark | AF-8b-2 |
| Table, Form, Detail, Board | Built | D2, D3, D3b |
| Chart, Stat | Built dark | D4, D4b, D4c |
| Sheet of line items | Built dark | D17a |
| Calendar grids, Timeline core | Built, part | D5, D6 |
| Rail counts and views in the rail | **Not built** | AF-3 |
| `header` and `sections` | **Built, dark** (`HeaderDef` and `PageDef.header` in `studio_manifest.py`) | AF-7 |
| Checklist, Map, Documents, Gallery, Activity feed, Queue board | **Not built** | D9, D10, D13, D19, D22, D30 |

Each frame slice sits behind `NEXT_PUBLIC_STUDIO_APP_FRAME`. The page keys `layout` and `regions` do not exist yet.

## 2. Rules that bind this spec

1. **D12.** A manifest sets no colour and no pixel size. A layout is a preset of regions and blocks. It is never free styling.
2. **One look.** Tokens only. Status colour comes from `statusAccent.ts`. Light and dark, three densities, member accent. A layout adds no palette and no hand-built control.
3. **§5.5 caps.** 8 pages, 4 rail sections, 12 rows in a section, 8 tabs on a page, 12 cells on a page, 6 tabs on a record, 4 related lists, 8 rail counts.
4. **D205.** A vertical is a preset over core blocks. A layout preset follows the same rule.
5. **R6.** A page with no `layout` validates and draws as before. The new keys are optional.
6. **R7.** Each rule below names its fence. A rule with no fence is advisory.

## 3. Shared rules for every layout

These apply to all 14 layouts. The catalog does not repeat them.

| Topic | Rule |
|---|---|
| States | Loading is a skeleton in the shape of the block. Empty says what the page is and gives one next action. Error says what failed, says whether data is safe, and has Retry. No-permission says what the member lacks and who to ask. A filtered-empty differs from a true-empty. No page is ever blank. |
| Header | One title, one sentence, one count, one primary action at top right. |
| Keyboard | Tab order follows reading order. Each pointer act has a key act. Esc closes a panel or dialog and returns focus to the opener. |
| URL | Page, tab, record, filter and layout live in the URL (§5.5 rule 4). The page preset uses the key `preset`, because `layout` is the AF-4 switch. |
| Phone (390 px) | One column. Touch targets of 44 px. No act that needs hover. No horizontal page scroll. A wide table scrolls inside its own strip with the first column pinned. |
| Accessibility | Status never shows by colour alone. A live region announces a save and a failure. Drag has a menu or key alternative. |

Fence: LY-1 builds one component for the four states. A test refuses a local copy in a preset.

## 4. The catalog

Each entry gives the purpose, example apps, the regions, what is missing today, the layout by width, and a quality bar. The bar numbers are this spec's own proposals. They are not quotes from a source.

### L1. List and detail
- **Purpose:** pick one item and read it beside the list. **Apps:** support desk, contacts, shipment tracker.
- **Slots:** header, `list` (Table in compact row mode, or card list), `detail` (Detail block with tabs).
- **Missing:** a compact row mode in Table. A split pane with a selection state. AF-5 gives a side panel only.
- **Widths:** desktop 35/65 split. Tablet: the list, with detail as an overlay. Phone: the list, then detail full screen with Back.
- **Bar:** the selected row shows by more than colour. The detail title equals the row title. Back restores list scroll and filter. The list shows a count. A widen keeps the selection. No selection shows a placeholder with a hint.

### L2. Table workspace
- **Purpose:** find, compare, edit and bulk-act on many records. **Apps:** inventory, purchase requests, expense claims, candidates.
- **Slots:** header, filter bar with layout switch, Table, optional side panel, bulk bar.
- **Missing:** a bulk bar. Column reorder. (The filter bar exists, AF-4. Column hide is LY-2b.)
- **Widths:** desktop: full table, sticky header, record in side panel. Tablet: fewer columns, panel overlays. Phone: a card list of the first 3 fields, with filters in a sheet.
- **Bar:** the first column is a name, not an id. Active filters show as removable chips. At most two inline row actions, and the rest in a menu. The bulk bar appears on the first selection and shows the count. Editing opens a non-modal panel. The count shows total and filtered. A filtered-empty offers "Clear filters". A partial bulk failure lists the failed rows.

### L3. Board
- **Purpose:** move records through stages. **Apps:** hiring pipeline, sales, claim stages.
- **Slots:** header, filter bar, Board, record panel.
- **Missing:** shared filters between Table and Board (AF-4 gives the switch). (The phone stage switcher is LY-4b.)
- **Widths:** desktop: all columns, scroll past 6. Tablet: 3 columns. Phone: one column at a time with a stage switcher. Drag becomes a "Move to" menu.
- **Bar:** each column shows its name and count. Stage colour comes from `statusAccent`. A card shows at most 4 fields. Drag has a key path. A refused move snaps back and says why. An empty column shows a drop hint.

### L4. Dashboard
- **Purpose:** know the state of the work at a glance and jump into it. **Apps:** field-visit overview, clinic day.
- **Slots:** header with period control, `kpis` (Stat), `charts` (Chart), one `worklist` (short Table).
- **Missing:** a period control. A chart-to-filter link. Caps on tiles.
- **Widths:** desktop: 4 stats, 2 to 4 charts. Tablet: 2 columns. Phone: stats in 2 columns, charts stack by importance.
- **Bar:** the most important tile sits top-left. At most 6 stats and 4 charts. No pie, donut or gauge for an exact comparison. A tile click opens the filtered list. Each chart has a title with its unit and a text alternative. One colour per series across the page. Each tile has its own loading and error state.

### L5. Calendar and schedule
- **Purpose:** see and book things by time. **Apps:** field visits, appointments, shift roster.
- **Slots:** header with date navigation and Month, Week, Day and Agenda switch, Calendar, event panel, an "Unscheduled" list.
- **Missing:** the Calendar block on live records (D5 is part built). A conflict check on write.
- **Widths:** desktop: week grid. Tablet: day or week. Phone: agenda list by default, month as dots.
- **Bar:** Today is one click. An event shows time and title. Status shows by label and colour. The current period is in the title. Drag-to-reschedule has a key path. A conflict names the clash.

### L6. Record 360
- **Purpose:** everything about one thing, with its related records. **Apps:** customer, patient, vendor, asset.
- **Slots:** header (title, status, key facts, one primary action), tabs (Details, Related, Files, Activity), optional side panel.
- **Missing:** the `record` manifest key (task 3254, AF5b). The Activity tab (D22).
- **Widths:** desktop: header, tab body, 30% side column. Tablet: the side column sits under the tabs. Phone: one column, scrolling tabs, key facts first.
- **Bar:** the header shows the 3 to 5 facts a member needs first. One primary action. Related lists sit on one tab, at most 4. A tab shows a count. An edit never loses a draft. A permalink works. A missing record says "Not found or no access" and leaks nothing.

### L7. Work queue
- **Purpose:** work items one by one until the queue is empty. **Apps:** support desk, inbound requests, safety reports.
- **Slots:** header with queue counts, list, the open item, action bar.
- **Missing:** sort by age or priority. A "next item" act. Assign and snooze acts. (D30 covers token queues only.)
- **Widths:** desktop: list and item. Tablet: list overlay. Phone: item full screen with Next and Previous.
- **Bar:** the oldest or highest priority item comes first by default. Each item shows its age. After an act, focus moves to the next item. Undo lasts 5 seconds after a close. Counts show open and mine. An empty queue says "All clear" with the time of the last item. That is the success state.

### L8. Approval queue
- **Purpose:** decide yes or no on requests, with the facts to decide. **Apps:** purchase requests, leave, expense claims.
- **Slots:** list of pending, request detail (facts, lines, files), decision bar (Approve, Reject, Ask).
- **Missing:** a decision bar bound to a typed action with a reason field. A link from "Needs you".
- **Widths:** like L7. Phone: a card, then detail with a sticky decision bar.
- **Bar:** amount, requester and date are in the first view. Approve and Reject differ in label and place, not only colour. Reject needs a reason. No single-key Approve or Reject. The result shows who decided and when. A member cannot approve their own request. A request that changed since opening asks for a reload before a decision. Empty says "Nothing waits on you".

### L9. Form and step wizard
- **Purpose:** create a record, short (one page) or long (steps). **Apps:** new visit, expense claim, candidate intake.
- **Slots:** header, Form (one section or steps), progress, footer actions.
- **Missing:** a step model in Form. Draft save. A review step.
- **Widths:** desktop: a centred column with a max width. Phone: one step per screen with a sticky footer.
- **Bar:** use steps only for four or more groups. Progress reads "Step 2 of 5". Back never loses input. Required fields are marked in text. An error shows beside the field, with a summary at top, linked by `aria-describedby`. A final review step lists the answers with Edit links. The success screen shows the next action and a link to the record.

### L10. Gallery and catalog
- **Purpose:** browse by picture. **Apps:** inventory with photos, site photos, products.
- **Slots:** header, filter bar, Gallery grid, record panel.
- **Missing:** the Gallery block (D19).
- **Widths:** desktop 4 to 6 columns. Tablet 3. Phone 2.
- **Bar:** a fixed aspect ratio. Thumbnails load when they come into view. A card shows a title and at most 2 fields. Alt text comes from the title. A failed image shows a labelled placeholder. Empty offers Upload.

### L11. Timeline
- **Purpose:** see work over time with dates. **Apps:** installations, projects, maintenance.
- **Slots:** header with zoom, row list, time grid.
- **Missing:** live records and drag (D6 is part built). Dependency lines.
- **Widths:** desktop: list and grid. Tablet: a narrower list. Phone: a read-only dated list, with no grid.
- **Bar:** a Today line is always visible. Three zoom levels. A bar shows label and status. Overdue shows by icon and text. A record with no dates sits in "Unscheduled". The phone does not fake a Gantt chart.

### L12. Map and list
- **Purpose:** see where things are and pick one. **Apps:** field visits, shipments, sites.
- **Slots:** list, Map, record panel.
- **Missing:** the Map block (D10, a paid tile key is an owner gate, STU-Q8). A `geo` field. List and map sync.
- **Widths:** desktop 40/60. Tablet: the map with a list sheet. Phone: a List and Map toggle, never both.
- **Bar:** list and map select together. The map shows only filtered records. Pins cluster at scale. A count of unmapped records shows. The list works with no map, and it is the keyboard path.

### L13. Checklist and runbook
- **Purpose:** do steps in order and sign off. **Apps:** inspection, onboarding, SOP.
- **Slots:** header with progress, Checklist or step player, side panel for notes and files.
- **Missing:** Checklist (D9), Step player (D14), Capture (D24).
- **Widths:** desktop: the list with the current step expanded. Phone: one step per screen with large targets.
- **Bar:** progress reads "6 of 10". The current step stands out by more than colour. A step can hold a photo or a note. Leaving keeps progress. A blocked step names why. Sign-off names who and when. A required step cannot be skipped.

### L14. Document and settings
- **Purpose:** read a page of content, or set options. **Apps:** SOP page, policy, app settings.
- **Slots:** header, outline (optional), body (Document or sectioned Form), save bar.
- **Missing:** the Documents block (D13). A sticky save bar for Form sections.
- **Widths:** desktop: outline and body. Phone: the outline becomes a menu.
- **Bar:** each option has a one-line help. The save bar shows unsaved changes. A destructive option sits last and asks once. A change says when it takes effect. A save error keeps the edits. Body line length stays readable.

## 5. Build order

1. **L2 Table workspace.** Almost every app starts with a list. Table and the filter bar exist.
2. **L6 Record 360.** Every object needs a record page. AF-5 and D2 cover most of it.
3. **L3 Board.** The block is built. It gives the clearest demo of a pipeline.
4. **L9 Form wizard.** Every app needs entry. Only the step model is new.
5. **L7 Work queue, with L8 as a variant.** Ties to "Needs you".
6. **L4 Dashboard.** Stat and Chart are built. The preset arranges them and adds tile states.

Second wave: L5, L1, L10, L12, L11, L13, L14. Each waits for its missing block. A layout never ships with a "not built" card inside it.

## 6. The manifest model (LY-0)

A page gains two optional keys, `layout` and `regions`. The word `slots` is not used, because the top-level manifest key `slots` belongs to `package_host.md` (PKG-14 to PKG-16). The page key `side` (D11a) exists. The page key `header` is AF-7 and is **not built yet** (§11.3 pulls it forward). A layout adds no second `header` and no second `side`.

```
page: { id, title,
  layout: "list_detail" | "table_workspace" | "board" | "dashboard" | "calendar"
        | "work_queue" | "approval_queue" | "gallery" | "timeline"
        | "map_list" | "checklist" | "document_settings" | "app_home" /* LOOK-1 */,
  regions: { list?, main?, detail?, kpis?, charts?, worklist?, recent? /* LOOK-1, app_home only */, outline?, body? } }
```

**`bulk` (LY-2b, task 3356).** A page with the layout `table_workspace` may hold `bulk`: at most 3 action ids. Each id is a declared update (with a non-empty `set`) or delete of the `main` object. The validator refuses each other action, a repeated id and `bulk` on each other page. The consent counts these ids under `sends`. Fences: `test_studio_manifest.py` and `test_studio_consent.py`.

**The bulk bar.** The `main` table draws a checkbox on each row for a member who may write. The bar shows on the first selection, with the count and one button for each action. A button asks first, and then the app sends `{id}` through the door once for each selected record. The bar lists by name each record that fails or waits for an approval. A failed record stays selected.

**A card view.** The main table of a page with `bulk` draws as a table, also when its view has `emphasis: "card"`. The `emphasis` and `cover` keys then have no effect, for a viewer too. Fence: `viewBlocks.test.ts`.

**The selection.** The "Filter rows" box keeps the selection of the rows that it hides, and the bar and the question count them. A read drops each selected record that it no longer holds. A change of a server filter can reload the table, and then the whole selection goes. Fences: `bulkAction.test.ts` and `StudioBulkBar.test.ts`.

**A run and the pages.** Each page and view has its own selection. A run goes on when the member leaves the table, and a return shows that run, so no second run starts. A member who is gone gets a toast that names the rows that failed or wait. A full reload of the browser stops the run. Fences: `bulkAction.test.ts` and `StudioBulkBar.test.ts`.

**Edits in the IDE.** An edit takes out each `bulk` id that it makes unfit. Such an edit changes the layout, the `main` view or its object, or empties the `set` of an action (`lib/studio/bulkEdit.ts`). Fence: `bulkEdit.test.ts`.

**Not built.** The table has no "select all", and no IDE control writes `bulk`.

**Two patterns are not page layouts.** Record 360 (L6) is the quality bar of the AF-5 record page and the `record` key (task 3254). A page in `pages` has no record context. Form wizard (L9) is a step mode of the Form block that the AF-6 dialog opens. LY-3 and LY-5 build them there.

So the enum holds 12 values. LOOK-1 adds a 13th, `app_home` (§11.3). Its row is the last row of the table below.

**Rules.**
1. A region holds view ids. The table below gives the block type and the cap of each region. A bar (filter, bulk, decision, progress, save) is a frame part or a block mode, not a region.
2. A page with `layout` has no `tabs`, no `cells` and no `side`. A page with no `layout` is the D11a page, unchanged (R6). The validator names the key to remove.
3. A region name outside the preset is refused. A required region that is missing is refused. A view of the wrong block type is refused.
4. The D12 scan walks the whole document, so it covers `regions` with no new code.
5. The AF-4 layout switch (`layouts` of a view, `layout` in the URL) is a different thing from the page `layout`. The page layout takes the URL key `preset`. Fence: `pageState.test.ts`.
6. **Deploy order.** The server that knows the keys goes live before a client or the IDE writes them, as for AF-2a.
7. Regions count against the 12 cells of a page (`MAX_CELLS_PER_PAGE`).

| Preset | Required regions (block type, cap) | Optional regions |
|---|---|---|
| `table_workspace` | `main` (Table, 1) | none. The side panel is the record page of AF-5 |
| `list_detail` | `list` (Table, 1), `detail` (Detail, 1) | none |
| `board` | `main` (Board, 1) | none |
| `dashboard` | `kpis` (Stat, 6) | `charts` (Chart, 4), `worklist` (Table, 1) |
| `calendar` | `main` (Calendar, 1) | `list` (Table, 1, the "Unscheduled" list) |
| `work_queue` | `list` (Table, 1), `detail` (Detail, 1) | none |
| `approval_queue` | `list` (Table, 1), `detail` (Detail, 1) | none |
| `gallery` | `main` (Gallery, 1) | none |
| `timeline` | `main` (Timeline, 1) | none |
| `map_list` | `list` (Table, 1), `main` (Map, 1) | none |
| `checklist` | `main` (Checklist, 1) | none |
| `document_settings` | `body` (Document or Form, 4) | `outline` (derived from the body ids, no view) |
| `app_home` | none | `kpis` (Stat, 4), `worklist` (Table, 1), `recent` (Table, 1) |

A preset whose block is not built (calendar, gallery, timeline, map, checklist, document) stays out of the validator enum until its block lands. So LY-0 ships the first six values only: `table_workspace`, `list_detail`, `board`, `dashboard`, `work_queue` and `approval_queue`. Each later value joins in the slice of its block. LOOK-1 adds `app_home` as the seventh value of the validator.

**What LY-0 changes (the validators that refuse a layout page today).**
- `_check_pages` in `studio_manifest.py` says "A page needs tabs or cells". It accepts a page with `layout` and `regions` instead.
- `readPage` in `pageModel.ts` returns null when `hasTabs === hasCells`, so the client drops the page with no message. It reads a layout page.
- `dropViews` in `draftEdit.ts` strips views from cells and `side` only. It strips them from `regions` too, so a deleted view leaves no dangling region.
- `frameEdit.ts` and `pageLayout.ts` (AF-11a) work on cells. They refuse an edit on a layout page, with a plain sentence, until a later slice teaches them regions.

**Fences (R7).** `tests/unit/test_studio_manifest.py` (valid, each bad region, a missing region, a wrong block type, an old manifest, a colour key, a layout page with cells). `test_studio_manifest_ts_parity.py` and the golden schema `tests/unit/golden/studio_manifest.schema.json`. `pageModel.test.ts` (a layout page reads, caps equal the schema). The `draftEdit` and `frameEdit` tests (a deleted view, a refused edit).

**Tier.** LY-0 changes the manifest validator, so it is HIGH. It needs an independent verifier and an Opus diff review.

### 6.1 The steps of a form view (LY-5a)

**Owner decision (task 3318, answer `21f1ee2d`).** A form view gets an optional key `steps: [{title, fields}]`. The validator checks that each field is used once. A form with no `steps` does not change.

**Rules.**
1. `steps` sit on a form view of an object. A view of another block takes no `steps`. A form with own `inputs`, `lines` or a logic `submit` takes no `steps`.
2. The fields of the form are the `fields` of the view, else each field of the object. An autonumber, a lines relation and the target of a `formula` or `rollup` rule are left out, as in `formFields`.
3. Each field of the form sits in exactly one step. The validator refuses a second use, a missing field and an unknown field.
4. A step has a title and 1 field or more. The title is not blank and holds no control character.
5. A view has 1 to 10 steps (`MAX_FORM_STEPS`). A title has at most 60 characters (`MAX_STEP_TITLE`). `manifest.ts` holds the same numbers.
6. Consent classes each new field as `none`, so steps widen nothing.
7. The draft editor keeps a stepped form valid. A deleted field leaves its step, and an empty step goes. A new field joins the last step. A view that changes its object loses its `steps`.
8. **Deploy order.** The server that knows `steps` goes live before a client or Mira writes them (rule 6 above).

**Non-goals of LY-5a.** No renderer, no wizard, no progress line, no review step, no draft keep and no flag. The 4-step line of L9 binds LY-5b, so the validator accepts 1 step or more.

**Fences (R7).** `test_studio_manifest.py`, `test_studio_manifest_ts_parity.py`, `test_studio_consent.py`, `test_studio_frame_tools.py`, the golden schema and `draftEdit.test.ts`.

**Verification.**
- `uv run pytest tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_consent.py tests/unit/test_studio_frame_tools.py -q`
- `uv run python scripts/affected_tests.py --run`
- `uv run ruff check packages/acb_common packages/acb_skills`
- `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio`

## 7. How Mira picks a layout

`studio_describe` gets the presets, the regions of each and this table in its existing `frame` part (AF-8a). It adds no second part.

| Words in the description | Layout |
|---|---|
| list of, browse, directory, details beside | L1 |
| track, manage, spreadsheet, bulk, inventory | L2 |
| pipeline, stages, status columns, hiring, kanban | L3 |
| overview, KPIs, summary, how are we doing | L4 |
| schedule, appointments, visits by date, roster | L5 |
| customer, patient, profile, everything about | L6 |
| inbox, tickets, triage, requests to handle | L7 |
| approve, sign off, needs approval | L8 |
| submit, apply, intake, claim, new request | L9 |
| photos, catalog, products, cards | L10 |
| plan over time, Gantt, deadlines | L11 |
| where, route, sites, on a map | L12 |
| checklist, inspection, SOP steps, procedure | L13 |
| policy, wiki, settings, configure | L14 |

One primary layout for each page. When two match, the second gets its own page. Mira states her choice in one sentence, and the member may change it. Fence: the LY-8 eval of 14 prompts.

## 8. Slices

Each layout slice has four parts: the preset component built on `StudioPage` and the existing blocks, its states from LY-1, Mira and IDE support from LY-8, and captures. The UI gate binds each one: four captures (light mode, compact density, a changed accent, 390 px) and the app beside a built-in app (§5.5 rule 9). Owner preview per D145.

| Id | Task | Slice | Done when |
|---|---|---|---|
| LY-0 | 3313 | Preset model: `layout`, `regions`, validator, TS twin, golden, the four validator changes of §6 | An old manifest validates. A bad region fails to publish. First six values only. HIGH, dark **Status: BUILT, dark (2026-11-15, PR 2354).** LY-2 adds the first renderer (the table workspace). Nothing writes `layout` before LY-8. |
| LY-1 | 3314 | Shared states component | Every preset uses it. A test refuses a local copy. |
| LY-2 | 3315 | Table workspace: the layout, the shared states, the count line, and a table that keeps 40rem and scrolls in its own strip | The layout and states of the L2 bar. The column hide and the bulk bar are in LY-2b (task 3356), by the LY-2 audit on task 3315 (2026-11-15). The active-filter chips, the phone card list and the tablet panel overlay have no slice yet. **Status: BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2363).** |
| LY-2b | 3356 | Table workspace: column hide, kept in the URL | A member hides columns. The first column never hides, and one column stays. **Status: BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2386): the column hide.** The owner chose "Only a bulk action that the app declares" (task 3356, answer `5e83e927`, 2026-11-15). **BUILT, dark behind the same flag (2026-12-04, task 3356): the bulk bar. §6 holds its rules.** |
| LY-3 | 3316 | Record 360, as the AF-5 record page | Meets the L6 bar. Needs `record` (task 3254). **Status: PARTLY BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2364): the key facts in the header, the Files count and the not-found sentence.** Left: the main action in the header, the cap of 4 related lists and their counts, the Activity tab (D22), the side panel and the draft keep. |
| LY-4 | 3317 | Board | Shared filters with L2, phone stage switcher. **Status: PARTLY BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2365): the board preset with the shared states, the count line and the sideways-scroll cue.** Left: filters shared between a table page and a board page, the tablet column rules and the drop hint of an empty column. **LY-4b status (task 3354): BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2383): on a phone the board shows one lane at a time, and the shown lane follows a keyboard move.** |
| LY-5a | 3318 | Form wizard model: the optional `steps` key of a form view | The validator, the schema, the TS twin, consent, the draft editor and `studio_describe` know `steps`. A form with no `steps` validates as before. No renderer, no UI and no flag. HIGH. **Status: BUILT (2026-12-04, task 3318): the model and the validator of §6.1. Nothing draws steps before LY-5b.** |
| LY-5b | 3318 | Form wizard drawing: a step mode of Form (after LY-5a) | The wizard draws at 4 steps or more (L9). Progress, Back keeps the input, and a review step. Not built. |
| LY-5c | 3318 | Form wizard: draft keep | The member leaves a form and finds the input again. Not built. |
| LY-6 | 3319 | Work queue and approval | Next item, decision bar, success empty state. **Status: PARTLY BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2370).** Built: the `work_queue` and `approval_queue` presets. The list is beside the open item (35 and 65 percent) when the page is 896 px wide or more, and the list is above the item below that. The list has the shared states, with the 401 and 403 states and Retry only when a second try can pass. An empty queue says "All clear." in the success tone, with no action. A read that failed never shows "All clear". The list says when it holds only the first rows of the store. A click or Enter on a row title chooses the item, also when the app declares no `get`. The choice does not open the record panel and does not start the inline edit. The item reads the same list as the list, with its filter, the bar filter and the search. It loads with the list and shows nothing beside a state of the list. A choice that the list does not hold shows no other record, and the item says "That item is not in this list." After a choice, the page scrolls the item up and the focus goes to its new title. A return to the page does not move the focus. Below 896 px, "Back to the list" returns the focus to the row. A queue page has no Table and Board switch and no row filter box of its own. One link handler serves the queue, the table and the board, so a plain click on a title link does one act everywhere (task 4249). A Ctrl or Shift click still opens a tab and starts the edit. The list marks the row that the pane shows, with `aria-current`, a tint and a bar at its start (LY-6c, `genUITemplates.currentRow.test.ts`). Left: the decision bar of L8, where the app declares its own Approve and Reject actions and Reject asks for a reason (owner, task 3319, answer `0840893a`). Also left: no path from a queue to the record panel, the move to the next item after an act (LY-6b builds the `Previous item` and `Next` buttons, and the move after an act waits for the acts of L7 and L8), the sort by age or priority, the age of each item, the queue counts, the time of the last item in "All clear", and "Nothing waits on you" for an approval queue. |
| LY-6b | 3355 | Work queue: the `Previous item` and `Next` buttons on the open item, the tablet overlay and the phone item with Back | The `Previous item` and `Next` buttons step through the rows that the list shows, and stop at the ends. **Status: PARTLY BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2385).** Built: the open item of a queue has a `Previous item` button, a `Next` button and its place, such as "3 of 12". They step through the rows of the list, with its filter, the bar filter, the search and the bar sort. They stop at the first and the last row, and never wrap. They choose the way a row click chooses: they set `sel`, and the focus moves to the title of the new item. When the list holds only the first rows of the store, the place reads "3 of the first 50". They do not show when the item is not in the list, while the list loads, beside an error or beside "All clear". The list of a queue has no sort by a column header, because the item cannot see that order. So a queue on an object with no hot field that takes a sort has no sort control at all, and a queue in the floor view has none either, because the floor view has no list bar. Left: the list overlay on a tablet, and the item full screen with Back on a phone. Main draws the item under the list below 896 px, with "Back to the list". An overlay or a full-screen item is a second way to show the item, so this slice does not build it. The next item after an act (L7) waits for the acts of L7 and L8. |
| LY-7 | 3320 | Dashboard | Tile states, caps, tile-to-list link. **Status: PARTLY BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2367).** Built: the `dashboard` preset (stats, charts, worklist). Stats show 2 columns, and 4 when the page is 56rem wide or more, so a tablet shows 2 at compact density too. A laptop page under 56rem shows 2 also. The Home numbers follow the same width. A stat value is one line and is never cut. A long value takes two columns. It can leave a space beside it, because the screen order must stay the Tab order (§3). A target is written in the words of its measure. A 401 asks for a sign-in, and a 403 shows the no-permission state. Each tile and the worklist have the shared states, with Retry only when a second try can pass. The dashboard has no list bar. LY-0 holds the caps. **LY-7b status (task 3353): BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2382), with the strict rules of the owner.** The period control shows only when ONE date field fits every stat, every chart and the worklist: the same key, of type date or datetime, hot, with one label, on the object that each tile reads. The read object is the object of the source action. A view that declares another object takes the control and its link away. The control names the field. With no control, `?period=` filters nothing. Other things also take the control away: a tile that reads nothing, and a source that holds more than `MAX_FILTERS` minus 2 conditions. The store groups by the UTC day or month. So a group by a datetime period field, or a group by month of the period field, also takes the control away. A group by day of a date field stays, because a date bucket is a whole calendar day. "Last N days" is the last N calendar days up to today, in the time zone of the member. A date field gets `gte` the first day and `lte` today. A datetime field gets `gte` and `lt` instants at the first instant of each local day, because the store reads a day value as the whole UTC day. Under a period, a stat shows its total with no trend, no small line and no target. An empty count or sum shows 0, an empty average shows a dash, and an empty chart shows "No data". Only an empty worklist names the period: "No <noun> in the last N days". The URL holds the period as one `period` key, and a page change takes it away. A stat or chart tile has an "Open the list: <title>" button. It shows only when another page that the rail shows draws a table or board of the read object when it opens, and `mapView` draws that view with no problem card. A loading, refused or failed tile has no button. Under a period, a note says that Open the list does not keep this period. Fences: `periodModel.test.ts`, `AppFrame.period.test.ts`. A chart that groups by a datetime field removes that field from the period, until the store groups in the time zone of the member. **LY-7c (task 5113): the list keeps the tile filter.** **LY-7c-1 status: BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME`: "Open the list" keeps the tile filter and the period.** The URL holds only `tile`, `tpage` and `tperiod`, and never a condition. The list page builds the conditions again from the manifest, with the same `me` step as the list. The list filter is the tile filter, then the period conditions. An own condition of the list view must already be in the tile filter, and the read sends it once. The list shows a "From <tile title>" chip with Clear, and the dashboard note about the period is gone. Acceptance of LY-7c-1: the filter is tested with the period on and off, for a date field and a datetime field. A join of more than 8 conditions gives no link. An own condition outside the tile filter gives no link. A list page whose bar reads another object gives no link. The floor view has no list bar, so its tiles have no link. A loading, refused or failed tile has no link. On a list from a tile, "All" is not active, and a click on any saved-view chip clears the tile. A list over 100 rows says that it shows the first 100. Back returns to the dashboard. Fences: `AppFrame.tileLink.test.ts`, `periodModel.test.ts`, `pageState.test.ts`, `usePageState.test.ts`. A known gap that is older than LY-7c: a stat or chart tile sends a literal `me` to its aggregate read, and the server refuses it, so a "my" tile does not load and has no link. **LY-7c-2 status: BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME`: a click on a group of a chart tile opens the list of that group.** A chart tile with an "Open the list" link takes a click on a bar, a slice, a funnel stage, a ring, a calendar day, a gantt row, or a column of a line or an area. A menu "Open a group" under the chart gives the same groups to the keyboard. The URL adds one `bucket` key: `e` for the group with no value, or `v.` and the key of the group. The list page builds the conditions again from the `group_by` of the tile source (`bucketFilter.ts`). The group with no value is `is_empty`. A text, an email, a relation and a select option are `eq`. A number is `eq` only when its text goes to a number and back with no change. A day is `gte` and `lte` that day, and a month is `gte` its first day and `lte` its last day, in UTC for a date and a datetime. The "No" group of a checkbox is `eq false`, because the store adds a record with no value to "No" and `eq false` matches it. The list read is the tile filter, then the period, then the group. A join over `MAX_FILTERS` gives that group no link, and the tile keeps its own link. The chip says "From <tile title>: <field>: <group>", and Clear takes the tile and the group away. No link: the "Other" group, a group that the chart does not draw, a select value that is no option, a text over 200 characters, and the kinds scatter, box, heatmap, radar and waterfall. A stat tile has no group link. A list over 100 rows says that it shows the first 100. Fences: `bucketFilter.test.ts`, `AppFrame.chartPick.test.ts`, `StudioChart.pick.test.ts`, `pickedIndex` in `LiveChart.test.ts`, and the R8 suite `tests/unit/test_studio_chart_bucket_r8.py`. The R8 suite runs each case of `__fixtures__/bucketCases.json` on a real database with two tenants. For each group, the list read with the tile filter, the period and the group finds the same count as the aggregate. |
| LY-8 | 3321 | Mira and IDE | `studio_describe` knows the presets. The Pages tab has a picker. Eval passes. **Status: BUILT (PR 2372): `studio_describe` and the eval of 14 prompts on `layout_hint`.** The Pages-tab picker is LY-8b (task 3352). **LY-8b status: BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (PR 2381): the picker, the region rows and the note for left-out views.** |
| LY-9 to LY-15 | 3322 | Calendar, list and detail, gallery, map, timeline, checklist, document and settings | One slice each, after its block. |

## 9. Owner decisions (2026-11-14, task 3312)

The owner took the recommendation on all three questions.

1. **The preset replaces the grid for a page.** A page has one source of layout (rule 6.2).
2. **The `layout` enum is closed.** A spec change adds a value, in the slice of its block.
3. **D9 (Checklist) and D22 (Activity feed) come first** among the missing blocks, because L13 and L6 need them.

## 10. Limits of the research

The note read Android canonical layouts, NN/g on data tables, empty states and dashboards, and IBM Carbon dashboards in full. It read Airtable, Salesforce and Visa wizard pages only as search snippets. Material 3, Apple HIG, NN/g master-detail, and Polaris pages failed to load. The note read no Atlassian, Carbon data table, Fluent, Linear, Retool, Glide or Softr page, so this spec makes no claim about them. Keyboard shortcuts and bar numbers are this spec's proposals.

## 11. Presentation: how an app looks, and how Mira makes it look good (STU-LOOK, task 3358)

**Owner ask, 2026-11-15.** Studio apps look like business back-office, with tables and boards first. The owner wants rich, modern screens inside the one Metorite look. When a member builds with Mira, she must work on the look and on the function. A table as the first screen can intimidate. The right first screen depends on the kind of app.

### 11.1 The gap, checked on main (2026-11-15)

| Fact | Where |
|---|---|
| An app with no `pages` gets one page for each object, and a dashboard page only when it holds a chart or a stat view. A page shows the views of its object, so it is usually a table. | `ai_studio.md` §5.5 rule 3, `defaultPages` in `pageModel.ts` |
| Mira's skeleton writes no `pages` (an AF-8a decision). So an app that she builds opens on a page for each object. | `ai_studio.md` row AF-8a |
| A template app declares its own pages. The field-visit template opens on a Dashboard with one stat and one chart. | `studio_templates/field_visits.json` |
| Mira picks a layout by keywords. Most words lead to a table (L2) or a board (L3). L4 is the only overview, and it shows numbers, not what needs me. | §7 of this spec |
| G13 (Mira checks her own screens) covers custom code screens only, in wave 3. | `ai_studio_rows/G13.md` |
| G6 (the build eval) scores function for each shape and has no look rubric. | `ai_studio_rows/G6.md` |
| In production the frame flag is off and the layouts are dark, so members see the old grid. | `NEXT_PUBLIC_STUDIO_APP_FRAME` |
| The page `header` key (AF-7) is BUILT, dark (2026-11-29). `PageDef.header` holds a `HeaderDef`, and `PageHeader` draws it. | `ai_studio.md` Group AF |
| No renderer draws a preset page on main. A layout page says "This page has no views" until LY-2 (PR 2363) merges. The "All clear" state is in LY-6 (PR 2370). | this spec, §8 |

### 11.2 What was read, and what was not

A narrow pass read **one docs page for each of five products**. WebFetch gives a model summary of a page, not the raw text. The pass saw no screenshot. So this section makes **no** claim about how a product feels.

| Product | Page read (a summary of it) | What it gave |
|---|---|---|
| Glide | A template page and the docs landing page | Nothing on a first screen. Both pages are marketing pages. **Not used.** |
| Softr | The list of building blocks | Block names only: Hero, Quick Links, Summary Cards, List, Grid, Table, Charts. It gives no order for a home page. |
| Notion | The guide to set up a team workspace | A teamspace acts as the homepage of a team, with nested pages and shared databases. It gives no layout. |
| Linear | The My Issues page | A task list first, grouped by urgency (urgent, blockers, cycle, other). Four tabs. |
| Airtable | The Overview layout page | An optional cover image and logo, a title, a description, then bookmarks to pages. Each bookmark has a description. |
| Attio | The page on navigating the workspace | The Home page holds upcoming meetings and your tasks, with a chat. |

**Patterns that two sources agree on.**
1. **"Needs me" comes first.** Linear groups by urgency. Attio lists the tasks that are due or overdue.
2. **A hand-made overview with a title and a sentence.** Airtable (Overview) and Notion (a teamspace homepage).
3. **Link tiles to the rest of the app.** Airtable bookmarks and Softr Quick Links.

**One source only. Do not build on it alone.** A cover image (Airtable). Summary cards (Softr). Grouping by urgency with no table (Linear).

**What this pass cannot say.** It saw no real first screen for Glide, Softr or Notion. It saw no field-visit, CRM or inventory app in use. It tested no look. The next step is a pass over demo apps and screenshots, which a person must look at. The wish for a friendly, modern look is a design goal in this section, not a finding of the research.

### 11.3 L0: the App Home preset

- **Purpose:** know what needs me and what is new, then go where I need. It is the first page of an app for people who do not live in a table.
- **Apps:** field visits, a clinic day, a small shop, a team tracker.
- **Parts, in reading order:**
  1. **Header:** a greeting with the member's name and one sentence about the app, drawn by `PageHeader`.
  2. **Numbers:** up to 4 stat tiles (D4), each with an icon from the icon list. A tile shows a trend when its stat has a date group.
  3. **Needs me:** a short list of the records that wait for the member. It has at most 5 rows and a "See all" link.
  4. **Quick actions:** the "New <Object>" buttons that a page already draws (AF-6). No new control.
  5. **Recent:** the last records as cards (§11.4), with an "All <objects>" link to the table.
- **Regions** (the closed enum of §6): `kpis` (stat, at most 4), `worklist` (table, one: needs me) and `recent` (table, one: the cards). `kpis` and `worklist` keep their names from the dashboard (§6), so one role has one name. `recent` is the one new region name. LOOK-1 adds it to the region set of §6. **No region is required.** A Home with none draws the header and the quick actions, and asks the member to add a number. The greeting, the sentence and the quick actions are not regions. They come from the member, the page `header` and the declared create actions. `app_home` is the **13th** value of the enum. This section is the spec change that adds it (§9, decision 2). The value joins in the slice LOOK-1.
- **Which view goes where.** The author names each view, as for every preset. The rule for Mira: `kpis` takes the stat views of the app, in order. `worklist` takes the table view of the main object that has a filter on the member (the `me` token). When none has one, it takes the view with a filter on an open status. `recent` takes the table view of the main object with the newest records first. The field-visit template has no view with a sort, so LOOK-1 adds a `recent` view to the fixture. LOOK-3 teaches Mira's skeleton to add one. When no view fits a region, the region stays empty and Home leaves its part out. Home has no `charts` region. A chart stays on the Dashboard page of the app, one row away in the rail.
- **The page `header` (AF-7) was a foundation of this rung.** AF-7 is now BUILT, dark (2026-11-29). Rule 5 of `orchestration_playbook.md` §6d says that a foundation rides with the first rung that needs it. So LOOK-1 builds the `header` key with its sentence and its count, and the hero variant of §11.4 comes after it. LOOK-1 also depends on LY-2 (the first renderer of a preset page, PR 2363) and on the "All clear" state of LY-6 (PR 2370). Both are in review now. Task 3315 (LY-2) blocks the demo task 3360.
- **Widths:** desktop: numbers in one row, then needs me and recent side by side. Tablet: two columns. Phone: one column in the reading order above, with the quick actions as a row of icon buttons under the header.
- **States:** a tile with no data says "No data yet" and keeps its height. An empty "needs me" is a success: "All clear". An empty "recent" says what the app holds and offers the "New <Object>" button.
- **Quality bar:** (1) the first thing a member reads is a sentence for them, not a column header. (2) At most 4 numbers. (3) One main action. (4) Each number links to its list. (5) No table above the fold. (6) The same page at 390 px, with no horizontal scroll. (7) Light and dark, from tokens only.

**Home as the default first page (owner decision 2, §11.8).** Rule 3 of §5.5 changes, behind a flag that is off by default. A new app with no `pages` and one stat view or more gets Home first. A page for each object follows, with "All <objects>" in the rail. An app with no stat view keeps today's pages.

Mira's design step (§11.5) adds the stat views, so a Home is real for the apps that she builds. A template app that declares `pages` keeps them.

The template `packages/acb_common/acb_common/studio_templates/field_visits.json` is static, and no flag gates it. So LOOK-1 does **not** edit it. The shipped template keeps its Dashboard page until the owner flips both flags. The demo runs on a fixture copy of the template with an `app_home` page first. After the flip, the slice LOOK-1b (task 3370) changes the shipped template: Home first, and the Dashboard page stays in the rail.

The new flag is a public client flag, like `NEXT_PUBLIC_STUDIO_APP_FRAME`. A public flag is global: the build fixes it for every org. So the demo (§11.7) names both flips. The slice follows the flag-list rule of the repo (`docs/flag_reload.md` and the flag tests).

### 11.4 Presentation variants, inside D12

D12 forbids a colour key and a size key. It does not forbid a choice of presentation. Each variant below is a **semantic key** on an existing block. The validator checks it. The renderer draws it from the one look (`DESIGN_SYSTEM.md`) with tokens only. None is a second renderer.

| Variant | Key (proposed) | Draws | Uses |
|---|---|---|---|
| Card list | `emphasis: "card"` on a table view | Each row as a card: a title, two fields, and an optional cover, avatar or icon. BUILT, dark (task 3388): `mapView` draws the Gallery block of D19a. The title is `card.title`, else the first text field. The card avatar and the card icon are still to come. | The board card parts, `ValueElement` for a person, `Badge` |
| Cover | `cover: <file field key>` with `emphasis: "card"` | An image at the top of a card. A failed image shows a plain plate with the icon. BUILT, dark (task 3388): the validator takes only a file field of the view's object. A card list with no cover draws no image box. A live card draws the plate until D24 serves the file. | An `attachments` image, never a raw id |
| Icon | `icon: <name of NAV_ICONS>` on a stat or card view | A small icon before the title. The stat view is BUILT (PR 2401), and the card view is still to come. | `Icon`, the 42 names of the icon list |
| Stat with trend | exists (D4) | The number and the change against the last period | `StudioStat` |
| Progress | `target: <number>` on a stat view | A bar for the share of the target, capped at 100 percent. BUILT (PR 2412): above 0, at most 1e12. | `ProgressBar` |
| Hero header | `hero: true` on the page `header` (after AF-7) | A larger title, the sentence, and an optional cover | `PageHeader` |
| Empty state with an icon | derived from the object icon | A large icon plate, one sentence and one action | The shared state of LY-1 |

**Not in this list.** A free colour, a per-app theme, a custom logo sized in pixels and a custom illustration for each app. These break D12 or need imagery that the product does not own. **An app accent colour** is the one D12 change worth asking about. The owner decided NO (decision 1, §11.8): the member accent, icons and images carry the look.

Each key is an optional addition to the model of §6, so a stored manifest stays valid (R6). Each key changes the manifest validator. So the part of a slice that adds a key is HIGH tier, with an independent verifier and an Opus review. The fence for each key is a case in `test_studio_manifest.py` and its twin. The D12 scan already walks the whole document.

### 11.5 Mira's design step

Today Mira plans the objects, the actions and the views. She does not plan the look. The design step adds three questions to her plan card (G2), before she writes `pages`:

1. **Who uses the app, and where?** Field staff on a phone, an office clerk on a desktop, or a manager who wants numbers. The answer decides the first screen.
2. **What is the first screen?** She takes it from the table below. A table is not the first screen by default. It stays one tap away behind "All <objects>".
3. **What does the sample data look like?** It looks real: names, dates, amounts and statuses of a small business. Never "Test 1" and never "Lorem".

| Audience and shape | First screen |
|---|---|
| Field staff, visits, jobs, a day to run | Home (L0), with the quick actions on top |
| A manager who wants to know how we are doing | Dashboard (L4) |
| A clerk who enters and edits many rows | Table workspace (L2), with a strip of 3 stats above it |
| A pipeline: hiring, sales, claims | Board (L3) |
| Requests to handle or approve | Work queue (L7) or approval queue (L8) |
| One customer, patient or asset at a time | Record 360 (L6) behind a list |

`studio_describe` teaches this table and the variants of §11.4 in its `frame` part, as it teaches §7 today. The layout picker reads the audience first and the keywords second. A live eval of the picker costs money, so it binds to the spend cap of decision 3 (§11.8).

**LOOK-3 status (task 3364, 2026-12-04).** BUILT, with no flag. `studio_draft` sends Mira to part `frame`. Mira answers the design questions from the brief and the one interview. Field staff get `app_home`. The plan card names the audience (`studio_plan` takes `audience`, not stored) and the first screen. Not built: the stat views and the `recent` view in the draft skeleton, which rest on the design text. Not built: seeded sample records, because the manifest has no key and no write path for them. Also not built: an audience-first `layout_hint`, which has no caller, and the card, cover and hero variants (LOOK-2). Fences: `test_studio_frame_tools.py`, `test_studio_interview_plan.py`, `test_studio_builder_tools.py`.

### 11.6 G13 for block pages, and the look rubric

**G13, moved earlier for block pages.** Today G13 reads captures of custom code screens in wave 3. This slice gives Mira the same loop for the block pages of the app frame.

After a change, the member's browser or the preview route captures the first page of the app. It captures desktop and 390 px, in light and dark. Mira reads the four captures against the rubric below and fixes what fails, in **one** fix round. The capture runs in the browser and never on the production box (D127.2). The credit cap of the build (J3) binds.

**The look rubric.** The same list serves G13 and G6. Each check is pass or fail, and the capture or the sample data is the evidence.
1. The first screen is not a bare table, unless the audience is a table audience (§11.5).
2. The first thing to read is a sentence or a number for the member.
3. At most 4 numbers. Each has a label and, where it can, an icon.
4. One main action, in the same place on each page.
5. No text runs out of its box at 390 px. Nothing scrolls sideways except a table in its strip.
6. Each empty state has one sentence and one next action.
7. Icons come from the icon list. A record with an image shows it.
8. The sample data looks real.

**G6.** The rubric becomes a column of the build eval: the pass rate of the eight checks for each shape. The replay half runs in the unit suite at no cost. Decision 3 (§11.8) allows one live run, at USD 2.00 at most, after the replay half passes. A second live run needs a new owner OK.

**The text layout report (owner answer d5037b67, task 3365, 2026-11-15: "Text layout report first").** The member's browser measures the first page on the preview route, at 390 px and at desktop width. It builds a report of numbers and flags. A pure function reads that report and the manifest against the rubric. No vision model reads a capture in this path. The browser half is LOOK-4b.

**Place.** The function is `check_look` in `packages/acb_common/acb_common/studio_look.py`. It does no I/O, reads no env var and has no browser code. The unit suite and Mira's tool both import it. The signature is `check_look(manifest, report, audience=None)`. The report may be `None`.

**The report** (`LayoutReport`, Pydantic, strict, extra keys refused). It holds two viewports, `mobile_390` and `desktop`. Each viewport holds these keys:

| Key | Meaning |
|---|---|
| `overflow_nodes` | Count of text runs outside their box |
| `scroll_x` | The page scrolls sideways |
| `scroll_x_outside_table` | The page scrolls sideways and the scroller is not a table strip |
| `stat_tiles` | Count of stat tiles on the first page |
| `first_element` | `kind` (`text`, `number`, `table` or `other`) and `text` |
| `empty_states_probed` | The browser opened the empty state of each view on the page. LOOK-4b must open them and set this flag |
| `empty_states` | One row for each empty state that the browser opened: `view_id`, `sentences` and `actions` |

**The verdict** (`LookVerdict`). It holds `checks` and `failed`. Each check has `n` (1 to 8), `name`, `status` (`pass`, `fail` or `not_measured`), `evidence` and `fix`. The `fix` is one plain sentence for a failed check, with no value of the member in it. `failed` lists the numbers of the failed checks.

**The threshold of each check.**

| Check | Reads | Fails when |
|---|---|---|
| 1 | Manifest, audience | The first page holds table views only, and the audience is not `clerk`. The first page is the page of the first rail row, else the first page. An app with no page is one page of all its views. |
| 2 | Report | At either viewport, `first_element` is not `text` or `number`, or its text is blank. |
| 3 | Report, manifest | A viewport has more than 4 stat tiles. Or a stat view on the first page has no `title`. |
| 4 | Manifest | A page lists more than 2 distinct action ids, in view `actions` and in a form `submit`. The check is named "At most 2 actions on a page". It does not measure the main action or its place. |
| 5 | Report | At 390 px, `overflow_nodes` is above 0, or `scroll_x_outside_table` is true. |
| 6 | Report | An empty state has other than 1 sentence or other than 1 action, at either viewport. The check is `not_measured` when `empty_states_probed` is false at either viewport. An empty list with the flag true passes. |
| 7 | Manifest | An icon of a view or of a rail row is not in `NAV_ICONS`. |
| 8 | None | Never. It is always `not_measured`. |

**What the checks do not cover.** The manifest holds no quick actions and no empty-state text.

So check 4 only counts the actions that a page lists. It does not measure the main action, and it does not test that it sits in the same place on each page. LOOK-4b measures that place, from the report. Check 7 reads the icon names only, so the image half is `not_measured`. Check 8 needs a person or a vision model (G9).

No report gives `not_measured` for checks 2, 3, 5 and 6, and never `pass`. Check 3 reads the label from the manifest, and it needs the report first.

**The audience input.** The audience is an argument, never a manifest key. Its values follow the table of §11.5: `field`, `manager`, `clerk`, `pipeline`, `requests` and `record`. It comes from Mira's design step (LOOK-3), which records the answer to question 1. Until LOOK-3 lands, the caller passes `None`, and check 1 then treats the audience as not a table audience.

### 11.7 Slices and the rung plan (D211)

| Rung | Demo (task) | Slices |
|---|---|---|
| **4b** | 3360: a fixture copy of the field-visit app opens on a Home overview in place of its Dashboard grid. An app with no `pages` opens on Home too, from a fixture. Light, dark and 390 px. | LOOK-0 spec (task 3358). LOOK-1 App Home, the `header` key of AF-7, the fixture and the default first page (3361). The shipped template changes after the flip. LOOK-2 presentation variants, first the icon on a stat and the card list for `recent` (3362). Blocked first by LY-2 (task 3315). |
| **4c** | 3363: Mira builds an app that looks good, names who uses it, and checks her screens. | LOOK-3 the design step, with the stat views and the `recent` view in Mira's skeleton, so that a Mira prompt gives a Home (3364). LOOK-4 G13 for block pages (3365), split in four slices (below). |
| Later | none | LOOK-1b the shipped field-visit template opens on Home, after the owner flips both flags (3370). LOOK-5 the look rubric in the G6 eval, live run (3366, within the cap of decision 3). |

**The slices of LOOK-4 (task 3365).** All four belong to rung 4c, and their demo is task 3363. Each slice has a gate label.

| Slice | What it builds | Gate label |
|---|---|---|
| **4a** | `check_look`, the report and verdict shapes, and the fixtures. BUILT (task 3365, 2026-12-04). No UI. | STANDARD, tests only |
| **4b** | Task 5073. The browser measures the first page on the preview route and builds the report. A vitest fence holds the shape. **Status: BUILT (2026-12-05, tasks 5073, 5152 and 5161).** The pure builder is `workbench/control_plane/src/lib/studio/layoutReport.ts`. It reads a plain tree and an injected `Measure`, so a test needs no layout. The fixture `tests/fixtures/studio_look_layout.json` holds a page with an overflow and a sideways scroll. The vitest `layoutReport.test.ts` and the pytest `tests/unit/test_studio_look_layout.py` read it, and `check_look` fails checks 2 and 5 on it. LOOK-4b-2 (task 5152, 2026-12-04) built the browser run. `src/lib/studio/layoutProbe.ts` opens the first page in a hidden same-origin frame at 390 px and at 1280 px. It calls `fromDom` and `browserMeasure` on the page body (`data-page-scroller`). The component `LayoutProbe` runs it on `/studio/package-preview` when the URL holds `?layout_report=1`. It sets `window.__studioLayoutReport`. The probe itself made no request until LOOK-4c-2, which adds one send. The first element now skips a control label and the title of a table block. The vitest `layoutProbe.test.ts` and the Playwright spec `e2e/studio-layout-report.spec.ts` hold it. The spec parses the report with `LayoutReport` and shows that `check_look` fails check 2 on a table. LOOK-4b-3 (task 5161, 2026-12-05) built the empty pass. At each width the probe opens the page again with `?layout_probe=empty`. In that frame the app frame reads through `emptyDoor`, which gives no rows. So each view draws its own empty state on its normal path, and no second render path exists. Each view gets a `data-probe-view` mark. `emptyProbes` finds the shared `EmptyState` box (`data-empty-state`) of each view, and the report sets `empty_states_probed` true. A view with no empty box, such as a form, gives no row. A page at the top of the window ignores the key. If the empty pass fails, the flag stays false. The vitest files `layoutReport.test.ts`, `layoutProbe.test.ts` and `AppFrame.test.ts` hold it. The Playwright spec shows that `check_look` measures check 6. Slices 4c-1 and 4c-2 carry the report to Mira. No visible surface changed. | STANDARD, UI gate (task 2855) |
| **4c-1** | Task 5074. The report route, the store and `studio_check_look`, with one fix round. See "Slice 4c" below. **Status: BUILT, dark (2026-12-05, task 5074).** The routes are `PUT` and `GET /studio/packages/{id}/layout-report` in `routes/studio/packages.py`. The store is `gateway/studio/layout_reports.py`. The tool is in the pack `studio-look`, which has no surface and is not in `FOLLOWS`. The GET gives `based_on` and the report of that hash, and the tool reads the manifest from the package read. Fences: `test_studio_layout_report.py`, `test_studio_layout_report_r8.py` (R8) and `test_studio_look_tool.py`. | HIGH, dark, no UI |
| **4c-2** | Task 5183. The preview route sends the report to the gateway. Four captures from lane-ui. **Status: BUILT, dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME` (2026-12-05, task 5183).** After the report, `probeAndSend` in `layoutProbe.ts` calls `sendLayoutReport` in `realDoor.ts` once. `getPackage` keeps `manifest_hash` for an owner answer only. Each hidden frame gives the hash of the draft that it drew. The page sends only when all frames give the same hash. So a viewer, a missing hash or a draft that changed during the run sends nothing. The URL can hold only `pkg`, `object`, `scope` and `layout_report`, so another page or view sends nothing. A refusal or a network error shows nothing, and the page does not try again. The body stays in the caps of the route. The page cuts the first text at 300 characters. A viewport with more than 40 empty states goes out as not probed. A body over 16 KiB is not sent. The chat parity row of the PUT is debt of wave P-9. Fences: `layoutSend.test.ts` and `e2e/studio-layout-report.spec.ts`. The four captures are not taken yet. | STANDARD, UI gate (task 2855) |

Check 8, the image half of check 7 and the live G6 run stay in LOOK-5 (task 3366).

**Slice 4c (design of 2026-12-04, task 5074).** Build 4c-1 after PR 3695 (task 4902) merges, because it gives the pattern.

**The report path.**
- `PUT` and `GET /studio/packages/{id}/layout-report` keep and read one `LayoutReport`. The store copies the pattern of `studio/screen_checks.py` of G16c-1. It is the tenant Redis, with a life of 2 hours and no migration.
- The key holds the member, the package and the `manifest_hash` of the draft. The `PUT` sends that hash as `based_on`. A different hash gets 409 and stores nothing. 4c-2 needs the package read to give this hash.
- Only the owner stores or reads. The code right is not necessary, because a block page holds no code. The route refuses extra keys and a body over its cap.
- The report holds text from the page. The tool strips hidden characters and puts that text in an `UntrustedFrame`.
- The model never passes a report to the tool.

**The tool.** `studio_check_look` takes `package_id` and `audience` (optional). The server reads the draft manifest and the stored report, and calls `check_look`. With no report for the current draft, it says to open the app in Studio. It never says that the page passed.

**One fix round.** The first answer of a run with failed checks says `fix_allowed: true` and gives the fix lines. Each later answer of that run says `fix_allowed: false` and gives no fix lines. A run with no run id gets `false`. The round counter works as the counter of G16c-1 does. It does not block a save that the member asks for.

**The credit cap (J3).** The tool spends no credit. The next model call of the fix round meets the cap, and the refusal `build_cap_exceeded` ends the run as `credit_cap`.

**The pack.** The tool goes in a new pack `studio-look`. The pack has no surface and is not in `tool_packs.FOLLOWS`, so it ships dark.

The reason: `studio` and `studio-more` beside email already hold 110 tools, the limit of one request. `studio-code` is not correct, because it needs the code right. This pack replaces the words "in the studio pack" of task 5074. The owner turns it on with a `TOOL_PACKS` line.

**Done when (4c-1).**
1. A replay test on a failing fixture gets one fix round, and a second call gets none.
2. A report of an older draft is not read, and a call with no report never says pass.
3. A member who is not the owner, and a different organization, store and read nothing (R8).
4. The tool is in `studio-look` only, and the golden matrix of the Studio packs does not change.
5. A refusal `build_cap_exceeded` during the round ends the run as `credit_cap`.

**Verify (4c-1).** Run `uv run pytest` on `test_studio_look.py`, the new route and tool tests, `test_tool_packs_registry.py` and `test_studio_split_matrix.py`. Run the R8 twin with `scripts/dev_db.sh`.

A live eval of the loop needs the owner OK (decision 3, §11.8).

**What rung 4b really holds.** It is the smallest path that works end to end. Three foundations ride with it (rule 5 of `orchestration_playbook.md` §6d). They are the `header` key (AF-7), the LY-2 renderer and the "All clear" state (LY-6). It does not need a change to Mira.

Rung 4c then teaches Mira to choose it. Each UI slice carries the UI gate: four captures from lane-ui (task 2855) beside a built-in app.

**The flips of the demo.** `NEXT_PUBLIC_STUDIO_APP_FRAME` and the new Home flag are public client flags. They are global, so a pilot organization cannot hold them alone. The demo runs on the local staging gate first (D145). Production gets the demo when the owner flips both flags, with a dated grant. Flags stay off until then.

### 11.8 Owner decisions (task 3358, answered 2026-11-15)

The owner chose "Take my three recommendations" on task 3358 (answer `db996bda`, 2026-11-15).

1. **An app accent colour (a D12 change): NO.** The member accent, icons and images carry the look. D12 stays.
2. **Home as the default first page of a new app: YES**, dark behind a flag first.
3. **The spend cap for the look eval: USD 2.00** for one live run, after the replay half passes. A second live run needs a new owner OK.

AI Studio is unpaused since D233 (2026-11-26), so the LOOK slices may build now.
