<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->

# This UI is themed — read DESIGN_SYSTEM.md first

`DESIGN_SYSTEM.md` in this directory is the contract, not a style suggestion.
The short version, because these are the three mistakes that actually happen:

⚠️ **The theming engine is RETIRED (owner directive 2026-08-31).** There is one
look, `src/app/globals.css` is the source, and every app renders in it. Four
themes, the `data-theme` attribute and the per-theme icon packs are deleted. A
member may still change **colour mode, density and accent** — those adjust the
one look rather than replacing it, and every rule below still binds because of
them. `DESIGN_SYSTEM.md` §0 is the detail.

⚠️ **An Aroh screen has its own design bible** (AROH-10, 2026-12-11). Before
you design or restyle anything that an Aroh build (`BRAND=aroh`) shows, read
`project-docs/specs/aroh_look.md`. It holds the exact palette, type, spacing,
gradients and the reference pictures.

1. **Never write a colour.** `bg-primary`, `text-muted-foreground`,
   `var(--success)` — never `#0ea5e9`, `hsl(…)`, or `bg-[#1a1b1e]`. On a
   coloured fill use the `-foreground` partner, not `text-white`.
   **`bg-sky-500` counts** — Tailwind's own palette is a hardcoded colour with a
   friendly name. See rule 7 for what to use instead.
2. **Never `import … from "lucide-react"`.** Use `<Icon name="Plus" />`, which
   owns the default size, the class contract and the unknown-name fallback.
   Only `lib/icons.tsx` may name the library. Aroh and Metorite draw the same
   pack, sizes and colour rules (task 7015). Ishaan, 2026-12-28: "can we use the
   same icon packs Metorite uses on Aroh?" Fence: `lib/iconPack.test.ts`.
3. **Never hand-roll a control.** `Button` / `Input` / `Select` / `Textarea` /
   `Badge` from `src/components/ui/`. The `--control-*` tokens carry the
   focus ring, the state layer and the label treatment, and no class string can
   express those. An accent override moves `--primary` under every one of them.
   **`Select` exists since S5** — a bare `<select>` wears the OS's own
   disclosure triangle, and 38 files had each copied their own class string
   instead. A **file input must be hidden** (`className="hidden"`) behind a
   `<Button>` that raises it, with the chosen filenames listed by the app:
   "Choose Files / No file chosen" is the browser's string in the browser's
   font, and the app cannot reach it.

All three are enforced by `src/lib/theme/conformance.test.ts` (**nine** rules:
literals, `lucide-react`, bracket classes, solid-button chrome, raw palette
classes, the `bg-accent text-accent-foreground` active pair rule 6 below forbids
— since S4 — since S5, raw `<select>`s and visible file inputs, since
WS-27ak, an `@base-ui/react` import outside `src/components/ui/`, and since
STU-MAPS 11c, a `maplibre-gl` import outside `src/components/ui/MapView.tsx`), which
carries a frozen baseline for existing debt: a file with no
budget must be clean, a baselined file may not get worse, and a baselined file
that got *better* fails until you lower its number — so the debt figures never
quietly become fiction. **If your change improves a baselined file, lowering
its number is part of your change**, not a follow-up.

Type scale: `text-sm` / `text-xs` / `text-[11px]` / `text-[10px]`. Do not invent
an off-grid size — `text-[12px]` is `text-xs` written the long way, and it also
opts out of the user's density preference, because `--ui-scale` reaches rem and
not px. In a `style` object, take the size from `TYPE` in `src/lib/typeScale.ts`,
which holds the same scale in rem. A generative-UI template never sets a font
size in px (fence: `src/lib/typeScale.test.ts`).

`npx vitest run src/lib/theme/` before you push.

## Every app renders through the theming engine — there are no app-local looks

*(Owner directive, 2026-08-10: "I want the UI for the projects to match the
theming configuration used in the Metorite… ensuring future development
considers it." It applies to every surface, not only Projects.)*

An app inside Metorite is a **projection of one product**, not a product
with its own visual identity. `/projects`, `/tasks`, `/email`, `/notes`, `/crm`
and everything after them draw from the same tokens, so a change to
`globals.css` repaints all of them together. The moment one app carries its own
palette, that app is the one that looks broken on the day somebody edits a
token, switches to light mode, or sets an accent — and nobody notices until
then, because a hardcoded value renders *fine*.

⚠️ Retiring the four themes (2026-08-31) did **not** relax this rule. It removed
the thing that used to EXPOSE a breach for free: one theme switch and every
hardcoded value announced itself. The breach is still a breach. Nothing shows
it to you now.

Twelve rules on top of the three above. Each one exists because somebody broke it:

4. **One vocabulary per concept, in `src/lib/` or `src/components/`, consumed by
   every app.** Status and lane colour is `src/lib/statusAccent.ts` — the single
   place a status, tag, board column, group header or pill becomes a hue. Before
   it there were three vocabularies plus a colour column
   (`pm_task_statuses.color`) that was stored and drawn nowhere, so every
   Projects board column rendered the same grey while the Tasks board next door
   was colour-coded. **Do not add a second palette.** If you need a hue a shared
   module does not express, extend the shared module.
   The **task words** a member reads ("To sort", "Sort now", "Maybe later") have
   one source too: `src/app/tasks/lib/viewTitles.ts`. No screen types one of them.
   Stored ids keep their old names. Fences: `viewTitles.test.ts` and U16 of the UX lint.
   The **card chip** vocabulary is the same rule one level up: `src/lib/taskCard.ts`
   decides which chips a task earns and names their tone (`muted` · `danger` ·
   `accent` · `warning`), and `src/components/TaskMeta.tsx` is the ONLY file that
   turns a tone into a class. A chip may also carry `hue?: AccentHue` — still a
   name, resolved through `statusAccent` — which makes it a filled pill instead of
   tinted text: a hue is an **identity** (which tag), a tone is a **measurement**
   (how late, how blocked). Chip keys may be namespaced `<kind>:<discriminator>`
   (`tags:ops`); anything classifying a chip reads `chipKind(key)`, never the whole
   key. Fences: `sharedTaskUi.test.ts`'s "the chip tone→class table" SEAM row, and
   `app/projects/lib/card.test.ts`'s assertion that every chip kind `cardChips` can
   emit maps onto a real `shownFields` key (S6).
   The same rule outside colour: **`src/lib/export.ts` is the one CSV-download seam**
   (`filenameFromDisposition`, `saveCsv`), consumed by Projects and the CRM. Its two
   traps are why it is shared rather than copied — the UTF-8 BOM, and the filename,
   which is the SERVER's, read back off `Content-Disposition` rather than composed here.
   Each app keeps only its own `exportQuery`/`exportPath`.
   `saveBlob` is the same save for any file, and `saveCsv` calls it (WS-27bm
   S8). **`src/lib/reportEmail.ts` is the one report formatter.** It builds one
   layout and draws it as the email, as a Markdown file and as the HTML the
   gateway lays out as a PDF. `app/projects/lib/reportFiles.ts` is the one
   download path. Fences: `reportEmail.test.ts` and `reportFiles.test.ts`.
   **`src/lib/numberFormat.mjs` is the one short-number formatter** (owner,
   2026-10-19). It writes 12.5 L and 1.35 Cr by default, and 12.5M and 1.35B
   for a member who chose the international system. The charts and the CRM's
   `compactMoney` use it. Do not write a second "k/M" formatter. Fence:
   `src/lib/numberFormat.test.ts`.
   **`src/components/ui/MapView.tsx` is the one map part** (STU-MAPS 11c,
   CRX §18 rule 5). It is the only file that imports `maplibre-gl`, and it
   loads MapLibre on first use. A CRM layout, the chat card and the screen kit
   draw a map with it. The host passes `transport` and `tokens`
   (`src/lib/maps/host.ts` for a page). Each URL of the style is `cc-map:`, so
   each call goes to our own host. `src/lib/maps/` holds the pure code and
   imports no engine. `scripts/maps-styles.mjs` writes the styles, copies the
   worker to `public/maps/` and fetches the glyphs and sprites. Its `--check`
   holds all three, and `styles.test.ts` runs the same check. Each tile goes through
   `src/lib/maps/tileLoader.ts`, the one tile loader: one call for each z/x/y.
   A controlled `view` keeps the contract on its prop doc (`ViewEchoes` in
   `src/lib/maps/geo.ts`). A page may echo each report, rounded or not. A page
   that does not echo sets a new `viewKey` with each command.
   A map that is a picture inside a page that scrolls passes `still`. Do not
   style the inner DOM of MapLibre from a host (CRX 11e-b).
   Each tile and boundary file of a page comes through the BFF
   `src/app/api/maps/[[...path]]/route.ts` (MAPS-1a D5), the one transport.
   It takes only the closed set of `requests.ts`, and a path outside it gets
   400 `bad_map_request`, never 404. 404 means only that maps are off for the
   company. It passes the bytes, 204, 304, 404, 429 and 503 as the gateway answers them.
   `If-None-Match` is the one header of the browser that goes on.
   Fences: conformance rule 9, `src/lib/maps/layers.test.ts`, `styles.test.ts`,
   `tileLoader.test.ts`, `requests.test.ts`, `e2e/map-view.spec.ts` and
   `src/app/api/maps/[[...path]]/route.test.ts`.
   A screen frame draws the same part through `@cc/ui/maps`
   (`src/lib/studio/kit/maps.tsx`, MAPS-1a D3). It is dark behind the fact
   `studio_maps`. Its transport is the lane `cc.maps.tile` of `ccBridge.ts`,
   and its colours are the `--cc-*` partners of `FRAME_COLOUR_ALIASES`. The
   lane takes from its own bucket, never from the bucket of the door. It
   answers `{status, bytes?, retryAfterMs?}`, so a frame reads 204, 404 and 429
   as a page does. ⚠️ Only a screen with the fact gets `SCREEN_MAP_CSP`, which is
   `FRAME_CSP` plus `worker-src blob:`. A credit link of a frame opens through
   `cc.maps.openCredit`, by the name of the credit, never by a URL. Fences:
   `ccBridge.test.ts`, `customScreenFrame.test.ts`, `kit/kitMaps.test.ts`,
   `screenVendors.test.ts` and `e2e/studio-map-frame.spec.ts`.
   `basemap="outline"` (STU-MAPS MAPS-1b-i) draws the boundary files with no
   street map, and it asks for no tile. A boundary 404 means maps are off, as a
   tile 404 does. The map card of the chat is `src/components/maps/MapToolCard.tsx`,
   and `src/lib/maps/card.ts` holds its rules. It reads the `map_card` event of
   `show_map`, `map_route` and their place names. The credit of GeoNames on it is
   the constant `PLACES_CREDIT`, never text of the event. `src/lib/maps/records.ts` is the one home of `colorOf` and
   `isApproximate`, so a CRM pin and a card pin draw alike. A map inside a
   scrolling page sets `cooperative`, so a wheel scrolls the page. A map of
   regions draws its legend (`regionLegend`) and reads a pressed region, and
   `fit="regions"` fits the filled regions. A fit that fills regions stops at
   `REGIONS_FIT_MAX_ZOOM`, under the zoom where each fill stops. A country fits
   its main land (`mainLandBounds`). A short map keeps room for each line of
   a pin name in the chat card (`nameRoom`) and the credit (`pointsFitPadding`). A fit of regions clears the legend and
   the credit (`regionsFitPadding`). A new size fits the map again, until the
   member moves it. Fences:
   `card.test.ts`, `records.test.ts` and `e2e/chat-map-card.spec.ts`.
   The districts of India (`india-districts`, MAPS-1b-ii) load only when a value
   has a district key (`hasDistricts` of `src/lib/maps/geo.ts`). Do not add the
   source to a map with no district, because the file is 623 KB.
   **`src/components/ui/StatTile.tsx` is the one stat tile** (AH-1). The
   chat templates, the report card and the App Home draw it. Do not add a
   second tile. **`src/components/ui/CardTile.tsx` is the one place tile.**
   **The App Home frame is `src/components/appHome/`** (`navigation_shell.md`
   §4.6). An app with a Home draws it, and the frame computes no number.
   `paneOpenHref` in `lib/nav.ts` is the one rule of the href that the
   sidebar opens. Fences: `components/appHome/appHome.test.tsx` and
   `lib/nav.test.ts`.
   **The Projects Home is `app/projects/home/page.tsx`** (AH-3).
   `app/projects/lib/projectsHome.ts` holds each rule of its figures, and the
   page computes nothing. Fences: `projectsHome.test.ts` and
   `home/page.test.tsx`.
   **The CRM Home is `app/crm/home/page.tsx`** (AH-5). `app/crm/lib/crmHome.ts`
   holds each rule, and the page computes nothing. `homeGate` in
   `components/appHome/model.ts` is the one gate of each Home. Fences:
   `crmHome.test.ts` and `app/crm/home/page.test.tsx`.
   **A report section draws with its Analytics panel** (WS-27bn R2b).
   `app/projects/lib/reportPanels.ts` maps a section to the panel's props
   and computes nothing. `Stat` in `AnalyticsPanels.tsx` is the one tile.
   Fence: `app/projects/components/reportVisuals.test.ts`.
   **The KPI strip of the Overview has one home** (WS-27bn RA-2).
   `app/projects/lib/kpiStrip.ts` holds the words and the rule of each of
   its six tiles, and `Stat` draws each tile with its `detail` lines. The
   tooltip of a tile is its rule. Fence: `app/projects/lib/kpiStrip.test.ts`.
   **A report row opens its task through `OpenTaskContext`** in
   `AnalyticsPanels.tsx` (WS-27bn RA-3). `ReportsView` provides the opener of
   the page. A row is a `ControlLink` to `/projects?task=<id>`. Do not add a
   second way for a panel to open a task. Fence:
   `app/projects/components/waitingPanel.test.ts`.
   **The "Agent runs" panel has one home** (WS-27bn RA-4).
   `app/projects/lib/agentRunsReport.ts` holds its words, the rule of each
   figure and the explicit ramp slot of each outcome. `AgentRunsPanel` draws
   the server's figures, and an `InfoTip` gives each rule to a keyboard and
   a touch. `overviewShown` hides the panel when the scope has no agent run,
   by RA-3's rule. Fences: `app/projects/lib/agentRunsReport.test.ts` and
   `app/projects/components/agentRunsPanel.test.ts`.
   **The "Quality" panel has one home** (WS-27bn RA-5).
   `app/projects/lib/qualityReport.ts` holds its words, the rule of each
   figure and the explicit ramp slot of each mark. Agents and People keep the
   slots of RA-2. `QualityPanel` draws the server's figures, and an `InfoTip`
   gives each rule to a keyboard and a touch. `overviewShown` hides the panel
   when the scope has no agent pull request, no reopen and no failed run.
   No text calls 100% the goal, and `qualityCopy` lets a test scan the words.
   Fences: `app/projects/lib/qualityReport.test.ts` and
   `app/projects/components/qualityPanel.test.ts`.
   **The forecast by count has one home** (WS-27bn RA-6).
   `app/projects/lib/outlook.ts` holds its words, the rule of each verdict
   (`forecastRule`), the band (`forecastBand`) and its explicit ramp slot
   (`FORECAST_SLOT`). `app/projects/lib/needsOwner.ts` holds the words of
   "Needs an owner". The server decides each figure and the order. Fences:
   `app/projects/lib/outlook.test.ts`, `app/projects/lib/needsOwner.test.ts`
   and `app/projects/components/forecastPanel.test.ts`.
   Since WS-27bn R5f round 1, `app/projects/lib/sectionIcons.ts` is the one
   icon map of the report sections. `app/projects/lib/sectionEmpty.ts` holds
   the one friendly line of a clear section, and the app, the email and the
   download read it. Fence: `app/projects/components/reportsRedesign.test.ts`.
   **`ReportView` in `components/genUITemplates.tsx` is the one report
   renderer** (owner directive, 2026-10-16). The chat card, the side panel,
   the file viewer and `/artifacts` draw a report through it. A visual draws
   through the template of its kind. Do not add a second chart or table for
   a report. Fences: `src/components/reportView.test.ts` and
   `src/lib/report.test.ts`.
   **`src/lib/autoOpenArtifact.ts` is the one rule** for a file a chat agent
   writes: `/chat` and the Projects rail both call it. Fence:
   `autoOpenArtifact.test.ts`.
   **Only the composer sends the typed mark** (WS-63 D-PZ-37). The chat
   composer, the shell's Ask field and the ⌘K draft send `typed: true`. A
   link such as `/chat?q=` never does. A pill, a choice,
   a card action, a feed starter, the Fix prompt, a retry and an edit send
   none. Words that a program puts in the box take the mark away until the
   box is empty. `src/lib/typedMark.ts` holds the rules. Fence:
   `src/lib/typedMark.test.ts`.
   **`src/lib/assistantCheckpoint.ts` is the one row shape** the chat
   translator (`api/agent/chat/route.ts`) saves (WS-27bm S10). The live
   stream names the requested agent in `author_email`. An `@name` turn names
   none, and the reconnect stream names none. Fence: `assistantCheckpoint.test.ts`.
   **Prose is `cc-prose prose`, never `prose-invert`** (WS-27bm S8). The
   typography plugin's invert variant hard-codes dark text, and this app
   turns light with the `.light` class. `.cc-prose` in `globals.css` points
   every prose colour at a token. **Chat Markdown has one renderer,**
   `MarkdownBody` in `MarkdownMessage.tsx`. Fence:
   `src/components/chatVisualReview.test.ts`.
   The token looks of an element are in `components/markdownComponents.tsx`.
   `MarkdownBody` spreads that map. The Detail of a custom screen draws its
   rich text with `lib/studio/kitMarkdown.tsx`, which spreads the same map.
   The kit build puts it in the place of `components/studio/detailMarkdown.tsx`.
   Change a look in the map, never in a copy. Fence:
   `lib/studio/studioKitClosure.test.ts`.
   **A remote image in agent Markdown loads only on a click.** Every
   renderer of agent text uses `MarkdownImage` as its `img`, and a renderer
   with `rehype-raw` also runs `rehypeGateRemoteMedia` after it. Both live in
   `src/lib/markdownMedia.ts` and `src/components/MarkdownImage.tsx`. Fence:
   `src/components/markdownImage.test.ts`.
   Two same-origin API paths load at once (WS-57 TR-4). One is the
   workspace file proxy. The other is one task attachment,
   `/api/projects/attachments/<uuid>/<name>`. Every renderer uses
   `MarkdownImage`, so that path draws at once in each of them. That
   includes the task card, the chat, a document and the artifact viewer.
   This is safe. The request stays on our origin. The gateway serves the
   file only to a member who can see its task.
   `app/projects/lib/inlineUploads.ts` builds the attachment URL of a pasted
   image. The task card passes `plainEmails` to `MarkdownBody`, so an
   @mention stays text. Fences: `markdownMedia.test.ts` and
   `app/projects/lib/inlineUploads.test.ts`.
   The task card draws `#123` as the task pill (WS-57 TR-5). It passes
   `taskRefs` alone, so the plugin changes only the `#123`s, and
   `taskRefResolverFor(root)`, so a number reads the task's own root
   only. The chat's output stays the same. The card's Markdown layer and
   the gateway's `prose_of` share the `markdown_cases` of
   `tests/fixtures/task_ref_cases.json`. Fences:
   `components/markdownChatGolden.test.ts` and `lib/taskRefs.test.ts`.
   The word form `task 123` links in the chat reply ONLY (task 1595,
   `taskRefs.ts` rule 8). It links only a task that the reply used
   (`lib/turnTasks.ts`), or by the «title» after it. Never look a word-form
   number up on its own (`TaskWordRef`). The prop `wordForm` holds what was used,
   and only `MessageBubble` passes it. The card, a generative-UI card
   and the gateway's saved links keep the bare `#123`.
   The fences of the word form are `lib/taskRefs.test.ts` and
   `components/chatTaskPills.test.ts`, over `lib/taskRefWordForm.cases.json`.
   **Untrusted HTML has one DOMPurify policy,** `src/lib/untrustedHtml.ts`.
   The email pane and the `.docx` viewer use it. A new raw-HTML sink
   (`dangerouslySetInnerHTML`, an `innerHTML` write, a `srcdoc`) fails
   `src/lib/htmlSinks.test.ts` until it is on that list with its gate.
   **An entity in chat text is one pill,** `src/components/ui/EntityPill.tsx`
   (WS-27bm S9). Do not draw a task, a project or a person as bold text or
   as a second chip. Fence: `src/components/ui/EntityPill.test.ts`.
   **A Claude cloud place starts no run** (CLD-3b, `metorite_forge.md` §19.4).
   `app/projects/lib/cloudHandoff.ts` makes the prompt and opens claude.ai. A
   `CloudPlace` has no `id`, so its id never goes out as a `connection_id`. The
   prompt never holds a title, a description or a comment. Fence:
   `app/projects/lib/cloudHandoff.test.ts`.
   **The pull request chip is one descriptor** (WS-55 EA-13d).
   `pullRequestChip` in `src/lib/taskCard.ts` builds it from the `pr` of a
   task row. `prChipTone` and `PR_STATES` in `src/lib/statusAccent.ts` give
   its tone and glyph. `TaskMeta.tsx` draws it as a link. The link opens a
   new tab, and it keeps the click, the key and the drag from the card.
   The gateway picks the pull request (EA3-48), so the client never picks
   one. A merged pull request alone takes the `success` tone.
   The strip of the board is `AgentWorkStrip.tsx`. The "Agent work" filter
   and "Ask an agent" (EA-13e) use the shared `Button`. Fence:
   `app/projects/lib/agentCard.test.ts` and `agentOversight.test.ts`.
   **A «mark» never reaches the member** (owner report, 2026-10-07). The
   server keeps its data fence, and `src/lib/fencedText.ts` is the one
   parser of it for display. Draw server text with `FencedText.tsx`, and a
   generative-UI string with `GenUiText.tsx`. That is `MarkdownBody` in its
   `inline` mode, never a second renderer. Fences: `fencedText.test.ts` and
   `genUiInlineText.test.ts`.
   **Each element of a chat turn has one place** (owner, 2026-10-08).
   `src/lib/chatPlacement.ts` is the one map from a tool to its kind. Do not
   guess a kind from a tool name in a card file. Add the name to the map.
   The rule of record is `projects_ai_chat.md` §24.
   - An element that needs the member stays in the flow, and `AskPin` keeps
     it in view.
   - **No card pins above the message box** (owner, 2026-10-23). Only a
     one-line status sits outside the thread. A card holds no scroll box.
     A long body uses `components/ui/ShowMore.tsx`. A typed message answers
     the one waiting question. The rules are C1 to C8 in
     `projects_ai_chat.md` §24.10. Fence: `src/lib/chatCardScroll.test.ts`.
   - **Amended 2026-11-27 (D234, `projects_ai_chat.md` §24.11).** With
     `WAITING_DOCK_ORGS` on, a card that WAITS on the member draws in the dock
     above the message box. It is the one card there, and only its body may
     scroll over its height cap. The dock has its own fold beside `RollupCard`. Every other card keeps the rules above, and
     with the flag off nothing changes. Keyboard rules K1 to K7 are in §24.11.
     A generative-UI ask stays in the
     thread until WD-2. The dock slice (WD-1) names the fences that change.
   - A read draws inside its step in the trail, closed, and never after the
     answer.
   - A write's receipt draws compact after the text. An answer card is one
     at most, after the text.
   - Fences: `chatPlacement.test.ts`, `askPin.test.ts`,
     `datasetTable.test.ts` and `tests/unit/test_chat_placement_classes.py`.
   - A card keeps its place in the stream (`projects_ai_chat.md` §24.9).
     Each `generative_ui` event carries `segmentCutoff`, and `genUiFlow`
     draws the text that came after a card below it. The live hook, the
     chat proxy and `chat_fold.py` stamp it the same way.
   - A step line of a long turn has one rule, `lib/stepNarration.ts`
     (task 5843, `projects_ai_chat.md` §24.13). Only a turn with the
     `step_narration` mark has step lines, and only a line that the model
     marks `[step]` is one. Unmarked text is always the answer. Never guess
     a step line from the shape of a text. `splitStepLines` takes each
     marked line out of the body and keeps each segment index, because the
     cutoffs count the segments. `MessageBubble` draws the lines in the flow while the turn
     works, and in the trail after it. Fences: `stepNarration.test.ts` and
     `e2e/chat-step-narration.spec.ts`.
   - `components/RecommendedBadge.tsx` is the one mark of a recommended
     option. Do not draw a star for it. Fences: `genUITemplates.test.ts`
     and `elicitationCard.test.ts`.
   - `src/lib/askAnswers.ts` is the one reader of the answer a blocking card
     already got. A card that has one draws as sent after any remount.
   - `src/lib/inAppLink.ts` holds the two rules of a chat link. Each in-app
     click sends `IN_APP_LINK_EVENT`, and a link to another site shows its
     host. Fence: `inAppLink.test.ts`.
   - `isInAppPath` in the same file is the one rule of an in-app path. The
     chat, the entity pill and the My Day feed use it. It refuses `//`, a
     backslash, a control mark and a path to another origin. Do not write a
     second check. Fences: `inAppLink.test.ts` and `feedHandled.test.ts`.
   - A link to a workspace file opens the app's viewer, never the raw file
     (owner report, 2026-10-16). `workspaceFileOfHref` in
     `src/lib/artifactKind.ts` is the one parser of that link.
     `artifactOpenSurface` in the same file is the one rule for the panel
     or the full viewer, and the file card and `components/ArtifactLink.tsx`
     both read it. `MessageBubble` provides the viewers. The link's `href`
     is `artifactViewUrl`, the Artifacts app with `?file=`.
   - A tab that opens a Markdown file address gets a 303 to that view
     (`rendersAsPage`). A Download button names `download: true` in
     `workspaceFileUrl`, so it always gets the raw bytes. Fences:
     `components/artifactLink.test.ts` and `artifactLinkRoute.test.ts`.
   **A send during a run steers it, through one seam,** `src/lib/chatSteer.ts`
   (owner, 2026-10-12). The composer has ONE main control, Send or Stop,
   and no send mode and no queue. Do not add a second send path. Fences:
   `chatSteer.test.ts` and `e2e/chat-steer.spec.ts`.
   **Server rows join a chat through one seam,** `src/lib/chatOrder.ts`
   (task 4146, `projects_ai_chat.md` §20.9). The recovery poll, the
   re-attach and the history load on open call it. The server's order wins
   for the rows that it returned, and no merge compares a timestamp or an
   id. A local row that the server does not know keeps its place. Never
   append a server row to `messages` in a hook or a component. Fence:
   `src/lib/chatOrder.test.ts`.
   **A long chat card rolls up through one seam,** `components/RollupCard.tsx`
   (owner, 2026-10-10). `src/lib/cardRollup.ts` holds the rules. The newest
   card stays open, unless it is a receipt (`receipt` prop, owner 2026-10-29): a
   receipt of a write that worked opens folded. A card that waits on the member never
   folds. *Amended 2026-11-27 (D234):* the waiting dock has its
   own fold, and the member may fold a waiting card there. A toggle by hand wins. A long card folds when it is not the newest. Wrap a new flow card in it, and do
   not add a second fold. The transcript follows its bottom on each change
   of size (`src/lib/stickToBottom.ts`). Fences: `cardRollup.test.ts`,
   `stickToBottom.test.ts` and `e2e/chat-card-rollup.spec.ts`.
   **Every chat card has one look** (owner, 2026-10-13). Its title row is
   `RollupHeader` or `CollapsibleCardHeader`, with an icon of the set. A
   template that has a title uses `TemplateHead`, so its title draws once.
   No card draws an emoji or a text glyph as an icon. A card that waits,
   such as a question or an approval, has a short title, and its text is in
   the body. The server cuts a long text at a word, with an ellipsis.
   Fences: `chatCardConformance.test.ts`, `elicitationCard.test.ts` and
   `tests/unit/test_ask_questions_text.py`.
   The body of a card has no hanging indent. It starts at the content
   padding, in line with the chevron (owner, 2026-10-10). A listed row is
   one line: number, title, status pill and open icon. Fence:
   `src/lib/cardDenseLayout.test.ts`.
   **A card key has one label,** in `CARD_FIELDS` in `src/lib/cardFields.ts`,
   and its kind draws its value. ⚠️ Read the map through `ownSpec`
   (`Object.hasOwn`) only. A key comes from tool and agent data, and
   `constructor` or `__proto__` read the prototype chain and broke a card
   (MCP-P1b-1 re-review P1). The Python fakes read that map and fail a
   card test that prints a key with no label (`tests/unit/_card_words.py`).
   A read result draws through `components/Readout.tsx`, with no
   id and no `[key]`. That includes the email and CRM reads. Fences:
   `cardFields.test.ts`, `readout.test.ts` and `readoutEmailCrm.test.ts`.
   **A table draws by its column kinds.** `src/lib/dataGridLayout.ts` holds
   the rules of the `dataGrid` template. A status is its chip, and the rows
   stack in a narrow box. A category column that the data names hides beside
   a status. Fence: `dataGridLayout.test.ts`.
   The grid is `components/genui/DataGrid.tsx`, and its title row is
   `genui/templateFrame.tsx`. The Table of a custom screen draws them too, so
   they and `ValueChip.tsx` import no chat renderer, router or fetch. Fence:
   `lib/studio/studioKitClosure.test.ts`.
   In the frame of a custom screen, `StudioTable` and `StudioBoard` only show
   rows. The kit build puts `lib/studio/kitGridWrites.ts` in the place of
   `components/studio/gridWrites.ts`. A new write control in either block
   must check `BLOCK_WRITES`. Import that module by its `@/` path only. Fences:
   `lib/studio/kitGridWrites.test.ts` and `lib/studio/studioKitClosure.test.ts`.
   ⚠️ **The BOM trap binds at every hop, and "keep it a `Blob` in the client" is only
   half of it.** `Response.text()` is a UTF-8 *decode* and a UTF-8 decode strips a
   leading byte order mark, so **a BFF proxy that does `await res.text()` and rebuilds
   the response deletes the BOM before the client ever sees it** — which is what both
   `api/projects/[...path]` and `api/crm/[...path]` did (measured on node v22: upstream
   `EF BB BF 4E 61 6D`, relayed `4E 61 6D 65`), and Excel on Windows then reads "Café"
   as "CafÃ©". A proxy fronting a binary-ish route reads `res.arrayBuffer()` and passes
   the bytes; it also forwards `Content-Disposition` and `X-Export-Rows`, because this
   proxy is the only route to them.
   Fence: `src/lib/export.test.ts`, which **runs** every proxy in `EXPORT_PROXIES` over
   a BOM'd `text/csv` body and compares bytes (a decoded compare cannot see a BOM at
   all), checks a 422 refusal from the same endpoint still arrives as readable JSON, and
   statically sweeps for the `NextResponse.json` content-type stamp that turns a
   `text/csv` download into `{}` with a 200. Add a proxy to that list when it grows a
   non-JSON route. *(The previous version of that fence asserted
   `toContain("await res.text()")` and claimed `res.text()` "keeps the bytes" — it
   pinned the defect in place. A fence that holds a bug still is worse than none.)*
   The studio proxy is not on that list. Its one non-JSON answer is the file of a record
   (STU-D13d), not a CSV. `app/api/studio/[[...path]]/route.test.ts` is its fence.
   **A route that passes a body on wraps its headers in `fileHeaders` of `src/lib/fileHeaders.ts`**
   (task 7262). A file comes from a member, a sender or a model, and an HTML or an SVG file opens as
   a page on our origin. The guard adds `nosniff` and the `sandbox` policy. Never add
   `allow-same-origin` to it. Fence: `src/lib/fileHeaders.test.ts`, which reads each `route.ts`.
   **A `blob:` address of a file that a person picked comes from `pickedFileUrl`** of the same file
   (task 7268), or after a check on a short list of picture types. A blob address has our origin and
   no policy, so a file that a browser can run gets none. The same test lists each place that names
   `createObjectURL`, with its reason.

   The same rule again, off the visual axis: **`src/lib/emailOtp.ts` is the one
   outbound-email seam** — `resendSender` (the transport, and the only place in
   this app that builds a Resend bearer) and `emailOtpFrom` (the one verified
   sender). WS-30 SC-2c's invite notification (`src/lib/inviteEmail.ts`,
   2026-08-24) **imports** both rather than moving or copying them: that file sits
   on the live auth path, so refactoring it is a sign-in outage, and a second
   transport would put a second `Authorization: Bearer` mint into the route tree —
   which `src/lib/gateway.test.ts`'s three-name allow-list refuses by name. A
   third consumer imports them too. **A caller that SENDS takes its sender from
   `mailSender` in `src/lib/mailTransport.ts`** (AROH-6, 2026-11-28), never from
   `resendSender` directly. `MAIL_TRANSPORT` picks Resend (the default) or an
   SMTP relay. That module is server only and is the one place that imports the
   SMTP library, so `emailOtp.ts` stays safe for a client component. Fence:
   `src/lib/mailTransport.test.ts`. Email bodies carry **no colour**: an email
   renders outside the theme system, so a hex value there can never follow the
   org's theme (fenced in `inviteEmail.test.ts`).
5. **A category and a name must resolve to the same colour.** Some apps know
   what a lane *means* (Projects has `STATUS_CATEGORIES`); some can only read
   what it is *called* (Tasks' stages are user-typed). Those two routes must
   agree, or the same lane draws two colours in two apps. Fences:
   `test_category_and_keyword_agree` and, on the gateway side,
   `test_seed_status_colours_match_the_shared_vocabulary` — which reads
   `CATEGORY_HUES` out of the TypeScript rather than mirroring it, because a
   mirror goes stale and then lies. **Seeded data counts as a UI decision**: a
   stored colour outranks a derived one, so a seed that disagrees silently
   overrides the shared vocabulary on every uncustomised project.
6. **Use the house tokens, not a synonym.** Active/selected is
   `bg-primary/10 text-primary` (the measured norm across `/tasks`, `/email` and
   `src/components`), not `bg-accent`.
   Radius: **the whole named scale is derived from `--radius`** in `globals.css`'s
   `@theme` block — `sm`/`md` step down, `lg` and `xl` both *equal* `--radius`,
   `2xl`/`3xl` step up. So every `rounded-<name>` utility is themed and none of
   them is a violation; only an arbitrary value (`rounded-[14px]`) escapes the
   theme. What still matters is **consistency between surfaces**: two boards
   drawing their columns at different radii look like two products even when both
   are themed.
   *(Corrected 2026-08-10. This rule previously claimed `rounded-xl` was a fixed
   12px that ignored Graphite and Material. It is not — `--radius-xl:
   var(--radius)`, i.e. identical to `rounded-lg`. The claim was mine and it was
   wrong; acting on it would have baselined ~274 correctly-themed occurrences
   across ~70 files as debt, which is a fence against a non-violation and worse
   than no fence at all.)*
   **Fence (S4):** conformance rule 6 matches the PAIR
   `bg-accent text-accent-foreground` — a file with no budget must be clean, the
   four remaining sites are baselined per file and can only go down, and
   `lib/statusAccent.ts` is excepted with its argument. `hover:bg-accent` and
   `bg-accent/10` are deliberately not matched. The radius half is **advisory**: nothing tests it, and
   nothing should — see the correction above.
7. **Categorical hues are a design-system decision too.** A set of colours that
   only has to be *mutually distinguishable* (contexts, tags, labels) still
   belongs to the tokens. **The ramp**: `--cat-1` … `--cat-12` in both modes
   (values in `src/app/globals.css`, mirrored in `src/lib/theme/themes.ts`,
   class strings in **`src/lib/categorical.ts`** — `categoricalAccent(name)`,
   never a hand-written `bg-cat-*` table). Pick the slot by hashing the item's
   NAME, never by array index. Never reorder the slots, which silently repaints
   everything already assigned.
   ⚠️ **A hash may only land on the first EIGHT.** `hashSlot`'s modulus is
   frozen at `HASH_SLOTS = 8`. Slots 9–12 (2026-08-31) exist for an explicit
   pick — a space's marker in Space Settings — and widening the modulus would
   recolour every context and tag in the product at once. `app/tasks/lib/contextColors.ts` is the worked
   adapter — it keeps only the hand-assigned @context slots and delegates the
   rest, the same shape `stageColors.ts` has over `statusAccent.ts`.
   This does **not** compete with rule 4, it completes it: a status resolves to
   a **semantic** tone (its hue is information), a category resolves to a **ramp
   slot** (its hue is only an identity). Two concepts, two mechanisms, no third.
   ⚠️ `bg-sky-500/10` used to pass every conformance regex — it is a named class,
   not a bracket class — which is how ~950 of them accumulated. **CI catches it
   now** (conformance rule 5, per-file baselines that only go down), but the
   baseline is large: a file already in it can still get worse up to its budget.
8. **A headless primitive is imported from `src/components/ui/`, never from the
   library.** D-PM-15 chose **Base UI** (`@base-ui/react`) as the one substrate
   for the primitive layer, on two conditions: every primitive arrives as a
   Metorite wrapper carrying `.cc-control`, `<Icon name>` and semantic
   tokens, and there is exactly one substrate. `src/components/ui/Modal.tsx`
   (WS-27ak) is the worked example and the only file in the tree allowed to name
   the library. **A dialog is not a `fixed inset-0` div** — before that wrapper,
   70 files carried one and **zero** trapped focus or set `inert`; that is not
   seventy bugs, it is a primitive nobody had written. Fences: conformance rule
   8 — nothing outside `components/ui/` imports the substrate; no second
   substrate in `package.json` (a vendored shadcn/`cva` registry pulling in
   `radix-ui` is the observed vector, not a hypothetical one); and none of the
   six converted `/projects` dialogs may contain `fixed inset-0`. ⚠️ **The
   import rule does NOT catch a hand-rolled dialog** — a `fixed inset-0` div
   imports nothing, which is how the 70 got there — so "a new surface uses
   `Modal`" is **advisory**, review-only. ⚠️ Base UI marks the background
   `aria-hidden` + `data-base-ui-inert`, never real `inert`: Ctrl+F still finds
   the page behind the scrim.
   ⚠️ `src/lib/outsideClick.ts` is **not** consumed by Modal, despite its
   docstring naming "Wave 2's Modal": Base UI brings its own outside-press
   handling with the start-and-end-outside rule the hand-rolled walker does not
   express. It stays the answer for a popover we do not build on the substrate.
9. **One read cache, and one loading vocabulary.** `src/lib/dataCache.ts` is the
   only stale-while-revalidate store, and `useCachedResource` is its React face.
   Do not add a second one, and do not add a data-fetching library beside it.
   Two rules bind every read through it. The cache gives back what it holds
   **immediately**, at any age. A revalidation **always** runs behind it.
   ⚠️ **The cache is memory-only, and bound to the signed-in member.** Keys are
   request paths, and a path says nothing about who asked — so two members on
   one browser share every key. `bindIdentity` (called in `AppShell`) empties it
   when the member changes, or when the org of the session changes (WS-53,
   2026-10-19). An unknown org changes nothing. Never persist it to `localStorage`,
   `sessionStorage` or IndexedDB: that puts one member's tenant rows on the
   device for whoever opens the browser next, below the gateway, where no
   row-level security reaches.
   The loading half is the same rule: **`loading` means NOTHING TO SHOW**, not
   "a request is in flight". A revisit that already holds the answer must never
   blank. Only a true miss earns a skeleton, and a skeleton comes from
   `src/components/ui/Skeleton.tsx` — never a hand-rolled `animate-pulse` bar,
   which is rule 3 one level down and had accumulated in twenty files.
   Fences: `dataCache.test.ts` (including a source grep for the storage APIs)
   and `useCachedResource.test.ts`. **Advisory:** nothing tests that a NEW
   surface adopts the cache instead of a cold fetch.
   **A timed read goes through the cache too** (STU-G16c-2, task 5162). The
   screen preview reads the draft files again each 10 s with `refresh` of
   `useCachedResource`. It reads only while the tab shows, and never over a
   read in flight. `startDraftPoll` in `lib/studio/draftScreens.ts` holds the timer,
   and the unmount removes it. Fence: `draftScreens.test.ts`.
   **The chat caches in `localStorage` live in one namespace per account**
   (PR #652). Build every chat key with `chatKey` in `lib/sessions.ts`. A
   switch of accounts deletes nothing, and a sign-out clears that account
   only. The design note is `project-docs/specs/projects_ai_chat.md` §23,
   "Chat cache namespaces and multi-account". Fence:
   `src/lib/railSessions.test.ts`, which greps for a raw chat key.
   **The appearance keys are per account too** (owner bug, 2026-10-11).
   Mode, density and accent live at `<key>:<email>|<orgId>`, and
   `lib/theme/scope.ts` moves the pointer that the boot script reads. Read
   and write them through `themeStorage`, never by a bare key. Fence:
   `src/lib/theme/scope.test.ts`.
   **The shell layout copy is per account too** (NS-7). It lives at
   `cc-shell-prefs:<email>|<orgId>` and holds the starred hrefs (`pins`),
   the `known` hrefs and preset names, never tenant rows. Only a layout that
   the server confirmed goes in it, and a sign-out clears that account's
   copy. Read and write it through `lib/shell/shellCache.ts`. Fence:
   `src/lib/shell/shellCache.test.ts`.
   **The sidebar folds are per account too** (owner, 2026-10-11). They live
   at `cc-sidebar-folds:<email>|<orgId>`, and a sign-out clears them. Read
   and write them through `lib/shell/sidebarFolds.ts`. Fence:
   `src/lib/shell/sidebarFolds.test.ts`.
   **The last route of each app with a Home is per account too** (AH-1).
   It lives at `cc-app-last-route:<email>|<orgId>`, holds paths only, and a
   sign-out clears it. "Where I left off" opens it, and never the Home. Read
   and write it through `lib/shell/lastRoute.ts`. Fence:
   `src/lib/shell/lastRoute.test.ts`.
   **The shell records the module on the screen** (USG-2). `AppShell` calls
   `lib/shell/usePresence.ts` once, and no app calls it.
   `lib/shell/usageKey.ts` maps a path to a closed key, and it never sends a
   slug. A new route root needs a row there. Fences:
   `src/lib/shell/usageKey.test.ts` and `src/lib/shell/usePresence.test.ts`.
10. **An app plugs into the shell. It never builds one.** *(D89, owner
   directive 2026-10-05.)* The owner said: "Future applications … should also
   follow the same UI/UX rules." The shell owns the top bar, the command bar,
   the bell, the assistant dock, the launcher and Home.
   An app declares a manifest on its `NavPane` in `src/lib/nav.ts`. The
   manifest names its team, a one-line purpose and its jobs. It also names
   its search, its "needs you" items, its Home cards and its agent.
   Do not mount a ⌘K handler, a palette, a `NotificationBell` or an assistant
   rail in an app. Declare a job or a provider instead. A job opens a form,
   and a person saves it. The AI tier may fill the form, and it never saves.
   `project-docs/specs/navigation_shell.md` §5 is the contract, and §5.3 maps
   every live app onto it.
   **Fence: `src/lib/shell/seams.test.ts`.** It fails on a ⌘K listener, and on
   an import of a bell, an assistant rail or a palette. That includes an
   import of another app's rail or palette. It reads every file outside
   `src/lib/shell/`, and it allows one file per seam inside it. The debt sits
   in `SEAM_DEBT` per app folder, and each number only goes down. A move
   inside one app is free.
   ⚠️ **Do not add a key to `SEAM_DEBT` to make a new app pass.** If the app
   needs a missing shell part, build it once in `src/lib/shell/` (NS-1),
   for every app.
   From NS-2, `src/lib/nav.test.ts` will also fail on a live pane with no
   team or purpose. Until then, the manifest half is advisory. R9 in
   `work_plan.md` §1 binds the app's spec to declare it.
   **A reminder looks and acts like a reminder** (RX-3, owner, 2026-11-01).
   My Day draws it in the Reminders band (`src/lib/shell/RemindersBand.tsx`)
   above the groups, with the Bell glyph and not the Calendar icon. The
   groups leave the three reminder kinds out. `reminderBand.ts` holds every
   rule of the band. `ReminderActs.tsx` draws Done and Snooze, and the band
   and the bell both use it. The acts write the reminder row through
   `reminderOpen.ts`, the one client of the routes, and never card state.
   Fences: `reminderBand.test.ts`, `reminderActions.test.ts` and
   `remindersBand.test.ts`.
11. **The shell bar is constant. An app never renders into it. Every app
   opens with `AppTopBar`, its one title bar: rail toggle, name, subtitle,
   actions, tools.** *(Owner direction, 2026-10-10.)* The owner said: "I
   don't want to have any of the individual apps' UI/UX elements be on the
   top bar." The shell bar holds the fold control, the logo, the command bar,
   the assistant, the bell and the activity control, and nothing else.
   ~~**Amended by the owner, 2026-10-11:** our Metorite comet signs the right
   end (`BarSignature`).~~ **Superseded by the owner, 2026-10-12.**
   ~~**Amended by the owner, 2026-10-12:** the account is the right end's
   last item (`BarAccount`), and our comet is the sidebar's foot
   (`MetoriteFoot.tsx`).~~ **Superseded by the owner, 2026-10-14.**
   **Amended by the owner, 2026-10-14:** the account is the sidebar's foot
   again (`AccountFoot` in `src/components/AccountSwitcher.tsx`). Open, it
   shows the avatar, the name and the muted email. Folded, it shows the
   avatar alone. It opens ONE menu, upward: the current account, the other
   accounts, Add, You, Settings and sign-out. The menu comes from ONE list
   (`accountMenu` in `shellNav.ts`). Add a new option there, in one line.
   The Metorite logo left the bar and the sidebar. **The Metorite mark signs
   the foot of the account menu** (owner, 2026-10-14). The `brand` group
   comes after sign-out: a 14px comet and the word "Metorite", in muted
   text. It is not a control and not a focus stop. Only the desktop menu
   shows it. A workspace with no logo keeps the comet as its badge. The
   right group has no `min-w-0`, so it never spills over the command bar.
   The classic frame and the phone keep their account surfaces. Fences:
   `src/lib/shell/shellAccount.test.ts` and `e2e/shell-account.spec.ts`.
   **Amended by the owner, 2026-10-10:** the shell's one bell and its one
   assistant toggle sit at the bar's right end. The owner said
   "they belong to the whole product, not to an app." The bell shows only while
   `NEXT_PUBLIC_SHELL_DOCK` is on (NS-6 slice 6a, `src/lib/shell/ShellBell.tsx`).
   The toggle follows in slice 6b. An app's own bell or tool never goes there.
   Fences: `src/lib/shell/shellBell.test.ts` and `e2e/shell-bell.spec.ts`.
   The app's bar sits under it, with the app's name as its one `<h1>`. The
   rail toggle and the tools live in that bar, never in the rail and never
   in the shell bar. A page under the bar titles itself with an `<h2>`.
   When the row runs out of room, it wraps its tools to a second line.
   `DESIGN_SYSTEM.md` §6a holds the shape. `navigation_shell.md` §5.2 rule 3
   holds the rule.
   **Fences.** `src/lib/shell/appBar.test.ts` reads source. It fails on a
   slot API, and on a file outside `src/lib/shell/` that reaches into the
   shell bar. It fails on a live pane or a Settings sub-page with no
   `AppTopBar`. It fails on an app name in the shell bar's markup.
   `e2e/app-title-bar.spec.ts` opens each live pane, My Day and the four
   Settings sub-pages at 1440 and at 390. It fails unless each page shows one
   `<h1>` and one app bar. Chat on a phone is the one named exception, with
   its reason in the spec. The same spec fails on a bar control out of the
   window or under the name. It checks Calendar at 1024, 960 and 800, and
   Email and Projects at 1024. At 900 and 1024, a long name must not part
   the rail toggle or the way back from the name.
   `src/components/pageHeading.test.ts` holds `PageHeader` and
   `SettingsHeader` to an `<h2>`. Add a new live pane to `APP_BAR_HOME` in
   `appBar.test.ts` and to `PAGES` in the e2e, in the same PR.
   `appBar.test.ts` fails when the two lists differ.
12. **A rail of named items uses `RailRow`. A truncated label gets
   `OverflowTip`.** *(Owner direction, 2026-10-10, with ClickUp's sidebar as
   the reference.)* Both live in `src/components/ui/`.
   - A row shows its actions on hover and on keyboard focus only. At rest
     the actions take no width, and the row shows its muted count.
   - The count gives way only on a row with actions, and only from sight.
     It stays in the row's accessible name.
   - A row that opens shows its chevron in the icon's slot on hover and on
     keyboard focus. The toggle stays a labelled button, so Tab reaches it.
   - On a phone the chevron has its own column, and the icon stays. Each
     row shows its `phoneActions`, one "···" that opens the row's menu.
   - A cut name shows whole in a dark tip after 400 ms. A name that fits
     shows no tip, and no row adds a native `title` to its name.
   - The Projects tree, the My Tasks rail, the Email folders and the
     WhatsApp triage rail use it. Do not draw a rail row by hand.

   **Fences.** `src/components/ui/RailRow.test.ts`,
   `RailRow.phone.test.ts` and `OverflowTip.test.ts` hold the markup and
   the tip's rules. `src/lib/railRows.test.ts` fails when a rail on its list
   stops drawing `RailRow`.

   Add a new rail to that test's `RAILS` list in the same PR. That step is
   review, and no test holds it. `e2e/rail-rows.spec.ts` measures the hover,
   the tip, the width and the phone drawer. `DESIGN_SYSTEM.md` §6b holds the
   shape.
13. **Every animation answers a member who asked for less motion.** An
   entrance shows at once, and a decoration stops. Only a status loop may
   stay. New motion uses the motion tokens and moves `transform` and
   `opacity` only.

   **Fence.** `src/lib/theme/motion.test.ts` fails when an `@keyframes` in
   `globals.css` has no reduced-motion answer. Put an exception in its
   `MOTION_EXEMPT`, with the reason. `DESIGN_SYSTEM.md` §4 holds the
   rules, and §9 and §10 hold the advisory rules for states and words.

   **A side panel has one motion** (task 7, owner 2026-11-22). A panel that
   docks at the right of a page opens in `components/ui/SidePanelMotion.tsx`,
   the assistant's dock form on the panel tokens. Do not give a side panel
   its own open or close. Fence: `src/components/ui/SidePanelMotion.test.ts`.
14. **Every UI change passes the UI gate** (owner directive, 2026-10-27).
   State the interaction in one sentence. Pass the ratchets. Put the four
   captures on a "Visual review:" line of the PR body. The gate blocks in
   build mode too. `DESIGN_SYSTEM.md` §11 holds the order and the rules.

   **Fences.** `src/lib/theme/motion.test.ts` holds the motion gates G1 to
   G4. `src/lib/uiGates.test.ts` holds G5 to G8: focus, drag, height and
   images. Each gate keeps today's count of each file, and a new violation
   fails.
   The "Visual review line" step of the Frontend job in `pr-check.yml` fails
   a PR body with no such line. `tests/unit/test_fence_lists.py` keeps that
   step in the required job.

   **The UX review** (task 5593). `UX_RUBRIC.md` holds the UX rules U1 to
   U16 and the judgement lines, each with its rank and fence. The rig runs
   the UX lint on each capture. A reviewer who did not build the change
   scores the captures, and a P0 or P1 finding blocks. Write the result on a
   "UX review:" line of the PR body. The "UX review line" step warns in build
   and blocks with the `harden` label. Rule fences:
   `src/lib/theme/uxLint.test.ts`.
15. **A new UI action needs a chat tool, or a row in the parity table**
   (owner rule, 2026-11-01). The table is
   `packages/acb_skills/acb_skills/chat_parity.py`, and the spec is
   `project-docs/specs/chat_parity.md`. Send each request through a seam or
   with a literal path, so the fence can read it.
   **Fence: `tests/unit/test_chat_parity.py`.**
16. **A rich editor adds `PasteGuard`** (task 7378). Pasted HTML can name
   nodes and set their attributes. `src/lib/editor/pasteGuard.ts` gives each
   attribute a type rule, by name. A new attribute name needs a rule there.
   **Fence: `src/lib/editor/pasteGuard.test.ts`.**

**What CI cannot catch, and you must.** There is no structural or layout test in
this tree: nothing asserts panel counts, shell adoption, mobile branches, or that
two apps draw a card the same way. The conformance suite checks nine regexes.
(`src/lib/sharedTaskUi.test.ts` is the nearest thing to a structural test and is
narrower than it sounds: it pins that a shared module is declared **once** and
that each app still imports it — never that a surface actually uses it.)
So the real check is `DESIGN_SYSTEM.md` §8: **look at the surface you changed
in a state you did not build it in** — light mode first, then compact density,
then a changed accent — and look at the neighbouring app too, because
continuity between two apps is exactly what no test in this repo measures.

⚠️ That check used to read "switch the theme to Fluent, then Material, then
Graphite", and it was the strongest tool in this document: a theme switch made
every hardcoded value announce itself for free. Retiring the themes
(2026-08-31) removed the tool and kept the problem. **Light mode is now the
highest-yield substitute** — most work happens in dark, so light is where a
hardcoded `#fff` or a missing `-foreground` partner surfaces. It is weaker than
what it replaces. Compensate by reviewing for the rule, not only by looking.
