# AF-7

Tier: LOW

Gate: AGENT-SAFE. After AF-1

## What

🔨 **BUILT, dark (2026-11-29, task 3155).** **Page headers and sections that fold.** It shows only when a manifest uses `header` or `sections`, so it needs no flag.

**The manifest (A2).** A page takes `header`: `text` (one sentence, at most 160 characters) and an optional `count` (`object`, and a `label` of at most 40 characters). A page takes `sections`: at most 6, each with a dashed `id`, a `title` of at most 60 characters, and 1 to 6 cells.

**The rules of A2.** A page holds tabs, cells or sections, and one only. All the sections of a page hold at most 12 cells. The text refuses a blank value and a control character, and each cap counts code points.

A count must name a declared object. A page with a `layout` takes a `header` but no `sections`. A rail count reads the cells of the sections. This slice regenerates the schema file and the golden file.

**The page.** `pageModel.ts` reads the header and the sections, and it drops each part that A2 refuses. `StudioPage` draws the header through `PageHeader`, and each section through `StudioSection`, a thin wrapper over the shared `CollapsibleSection`. A page with no `header` draws no `PageHeader`. The app frame gives the count through one door `list` read with `limit: 1`, as the rail count does.

**The fold state.** The browser keeps it in `localStorage`, under `cc-studio-fold:<app>:<page>:<section>`. A folded section stays folded after a reload. An open section drops its key. A blocked storage leaves each section open. No table and no server write.

**The edits.** `draftEdit.ts` removes a view from the sections too, and drops a section with no cell left. A removed object takes the header count that names it, and the sentence stays.

**Not built.** The Pages tab edits `sections` (STU-AF7e, below), but it cannot turn a page of cells into a page of sections. STU-AF7c teaches them to Mira, and the G1 skeleton writes no pages. A drag does not move a cell of a section, and no button moves a cell up or down inside its section. A sign-out does not clear the fold keys. Fences: `test_studio_manifest.py` (the caps), `pageModelSections.test.ts`, `sectionFold.test.ts`, `StudioSection.test.tsx`, `StudioPageHeader.test.ts` and `draftEditSections.test.ts`

## Follow-ups (STU-AF7b, task 4365)

🔨 **BUILT, dark (2026-11-30).** Three follow-ups of PR #3084. No migration and no flag.

**A header count with no list action.** The page draws no count. The Problems panel of the IDE now shows a warning at the path of the count. The warning names the action to add. The rule is the rule of the door (`verbMap`), so an action with a `set` value does not count.

**Why A2 gives no refusal.** Publish and rollback run A2 on a stored manifest, and a rollback runs it on an old version. A new refusal could fail a manifest that A2 took before. So `validate_manifest` stays as it was.

The warning reads the draft in the browser. A chat tool does not show it. The studio check tools add the missing record actions to a draft.

**A page with sections takes no change of layout.** `setPageLayout` returns the same draft, so the page loses no section, title or view. `presetDrops` returns 0. The Layout part of the Pages tab shows one sentence, and it sends the member to the Code tab.

**Fences.** `test_studio_manifest.py` holds the refusals of `count.label` and two pinned hashes. A change of a page default or a cell default makes the second hash fail. A new key of a page makes it fail too. `draftProblems.test.ts` holds the warning. `layoutEdit.test.ts` and `CellsEditor.test.tsx` hold the sections rules.

## Mira learns the keys (STU-AF7c, task 4365 item 4)

🔨 **BUILT, dark.** No migration and no flag.

**The tool texts.** The `frame` part of `studio_describe` states the rules of `header` and `sections`. It gives the five caps from the model constants, and one `sections_example`. The rules of the `studio` pack send Mira to that part for page headers and folding sections.

**The editor.** On a page with sections, the Columns picker of the Pages tab is off. One sentence says why, and it sends the member to the Code tab. The floor of the columns reads no section, so a smaller value could cut under a span.

**Fences.** `test_studio_frame_tools.py` validates the example, each cap and each refusal against A2. `CellsEditor.test.tsx` holds the picker.

## The header editor (task 4365 item 4)

🔨 **BUILT, dark.** No migration and no flag. The Pages tab shows only under `NEXT_PUBLIC_STUDIO_APP_FRAME`.

**The editor.** Each page card of the Pages tab edits the `header` of the page. A member types one sentence to add a header, and edits it in the same field. Remove header deletes the header with its count. The count picker offers the declared objects, and a count gets a label field and its own Remove control. A locked tab disables each control.

**The rules.** The model (`pagesTabModel.ts`) holds the rules of A2. The text and the label refuse a control character, and each cap counts code points. An undeclared object gives no count. Any page takes a header, a page with a preset or with sections too. Each act keeps every other key of the manifest.

**A blank text.** The editor refuses it, and one sentence tells the member to press Remove header. A blank label removes the label only.

**A count with no list action.** The editor adds no action. A save of the IDE adds a plain `object:<name>.list` action when the object has none. Until then, one line under the count says that the count needs that action. The line and the Problems warning read one rule (`countCanShow` in `draftProblems.ts`), so they always agree.

**Fences.** `pagesTabHeader.test.ts` holds the model and the A2 rules. `PagesTabHeader.test.tsx` holds the controls, the labels and the lock.

## The sections editor (STU-AF7e, task 4861)

🔨 **BUILT, dark.** No migration and no flag. The Pages tab shows only under `NEXT_PUBLIC_STUDIO_APP_FRAME`.

**The editor.** On a page of sections, the Layout part of the card opens `SectionsEditor`. Each section has a title field, Move up, Move down and Remove. A member adds a cell from the views of the app, removes a cell, and moves a cell to the end of another section. Add section takes a title and one first cell.

A blank title gets "Section N". Remove section asks first. A locked tab disables each control.

**The rules.** The model (`sectionEdit.ts`) holds the rules of A2, and it reads the caps from `PAGE_CAPS`. A page keeps one section, and a section keeps one cell. A page holds 6 sections, a section holds 6 cells, and all the sections hold 12 cells. The model gives a new section a dashed id, unique in the page.

A title refuses a blank value and a control character, and its cap counts code points. Each act replaces only the `sections` of the page, so every other key stays in its order. The rail count guard reads the cells of the sections now, as A2 does.

**A refused title.** The title stays as it was. One sentence under the field says why and says that the old title stays. The sentence goes when the member types again.

**Columns, presets and tabs.** `setPageCols`, `setPageLayout` and `addTab` return the same draft for a page of sections, so the editor sends nothing to A2. `sectionsPageWhy` gives one sentence for each, and the card shows the three sentences.

**Fences.** `sectionEdit.test.ts` holds the model, the caps and the guards. `SectionsEditor.test.tsx` holds the controls, the labels, the lock and the three sentences.

## Polish of the editors (STU-AF7f, task 4865)

🔨 **BUILT, dark.** No migration and no flag. The server and the Mira text do not change.

**One cell.** "A section needs one cell" is the tip of the disabled Remove of the cell. It is not a line under each section. A disabled Remove section carries its reason as a tip too.

**One line.** The card says in one line why a page of sections takes no preset and no tab. The two sentences stay two constants, so `sectionsPageWhy` does not change.

**A refused field.** A refused section title, header text or count label sets `aria-invalid` on its field. The field points at the sentence with `aria-describedby`. One rule in `globals.css` gives every field with `aria-invalid="true"` the danger border and the danger focus ring.

**One count.** `codePoints.ts` counts a text in code points, as A2 does. Both editors and `pageModel.ts` use it. `CommitInput` takes `maxChars`, the cap of the model, and sets `maxLength` to twice that cap. The field is then never stricter than the model. The model refuses a text past the cap, and its sentence says why.

**Fences.** `SectionsEditor.test.tsx` holds the tip, the one line, the invalid field and 60 emoji. `PagesTabHeader.test.tsx` holds the header fields. `fieldFocus.test.ts` holds the danger border.

## Done when

A folded section stays folded after a reload. A page with no `header` draws no `PageHeader`. `test_studio_manifest.py` holds the caps. Visual review
