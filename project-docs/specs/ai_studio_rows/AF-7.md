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

**Not built.** The IDE has no editor for `header` and `sections`, so a member writes them in the manifest. `studio_describe` and the G1 skeleton do not offer them yet. `tabEdit`, `layoutEdit`, `frameEdit` and `dropModel` do not edit a page of sections. A sign-out does not clear the fold keys. Fences: `test_studio_manifest.py` (the caps), `pageModelSections.test.ts`, `sectionFold.test.ts`, `StudioSection.test.tsx`, `StudioPageHeader.test.ts` and `draftEditSections.test.ts`

## Done when

A folded section stays folded after a reload. A page with no `header` draws no `PageHeader`. `test_studio_manifest.py` holds the caps. Visual review
