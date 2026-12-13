# Workbench

History of this file is in git (git log -p).

## Purpose
Control Plane (Next.js browser UI) and local development tools.

## Structure
- control_plane/ -- Next.js app (chat, email, agents, integrations, settings). Its own `AGENTS.md` and `DESIGN_SYSTEM.md` carry the UI contract.
- operator_console/ -- **SEPARATE** Next.js app (CP-8, D35): the staff-only, cross-org customer-management console. It shares the Customer Console's tables, NEVER `control_plane`'s routes, because the separation is a deployment boundary. **THEMING-EXEMPT (D35.4)**: do not apply DESIGN_SYSTEM, `@base-ui` or the eight rules there. Its own `AGENTS.md` carries the local contract.

## Module map (`control_plane/src/`)

Paths below are under `control_plane/src/` unless they say otherwise. Where an
entry says ONE or THE, a second copy is a defect.

### Email (`app/email/`)
4-panel email client (accounts sidebar, email list, email detail, AI chat) with multi-account Gmail and Microsoft support.
- `lib/mailbox.ts`: `pooledMailboxes` is the one rule of All inboxes, and `applyPoolChange` is the one reconciliation of the pool. Only `api.ts`, `mailbox.ts` and `types.ts` name `in_all_inboxes`. A bulk act reads `checkedRows`, never the raw `selectedIds`.
- `mapEmail` reads `also_in`. The gateway decides the pairs, so the row never filters on the separate flag. Fence: `lib/alsoIn.test.ts`.
- A new load in a view of one mailbox uses `guardedLoad`. Fence: `lib/mailboxSettings.test.ts`.
- `lib/connect.ts` holds the connect flow as pure decisions, and the components only draw it. ⚠️ No file under `app/email` links to `/integrations`. The admin-consent client ID comes from the gateway, never from a constant. Fence: `lib/connect.test.ts`.
- `lib/onboarding.ts` holds the guided setup and the sync banner rows. Fence: `lib/onboarding.test.ts`.
- `lib/reconnectBanner.ts`: the words of the reconnect banner when `needsReconnect` is true (task 4211). The banner never shows the raw sync error then. Fence: `lib/reconnectBanner.test.ts`.
- `lib/htmlPrefetch.ts`: `fetchMessageHtml` is the one fetch of a message's HTML. Fence: `lib/htmlPrefetch.test.ts`.
- `lib/draftAutosave.ts`: the three composers import each rule from here, and none keeps a copy. Each autosave carries every recipient. Fence: `draftAutosave.test.ts`.
  - ⚠️ Read the draft id inside the save, never when you schedule it. Do not clear the timer in the cleanup again. Do not call `cancel` on a send.
- `lib/draftSave.ts`: the gateway owns the HTML of a Gmail-web draft. ⚠️ Keep the HTML read in its own effect, behind `needsHtmlRead`. Fence: `draftSave.test.ts`.
- `lib/useDraftSession.ts`: ⚠️ an abort never falls back to `composeAssist`. `createDraftRounds` owns the rounds, and each composer ends its round before it shows other mail. Fences: `lib/useDraftSession.test.ts`, `e2e/email-draft-switch.spec.ts`.
- `lib/composerSize.ts`: ⚠️ do not put `min-h-0` on the body wrapper or `overscroll-contain` on the textarea. Fence: `lib/composerSize.test.ts`.
- `lib/markDone.ts`: the rules of Mark done (`email_app_master_plan.md` §6.6). `components/useMarkDone.ts` is the one gesture. The row menu, the bulk bar, the Done button and the key `d` call it. Fences: `lib/markDone.test.ts`, `components/markDoneMenu.test.ts`.
- `lib/storage.ts` and `lib/cleanOlderMail.ts`: ⚠️ a removal deletes the copy in Metorite only (D-EM-14), and no word may say that Metorite deletes mail in Outlook. `removalReducer` is the one state machine of the dialog. Fences: `storage.test.ts`, `removeOlderMailDialog.test.ts`.
- `lib/assistantSettings.ts`: `autoDraftRepliesOn` is true only for an explicit `draft_replies: true`. `lib/chatScope.ts`: a pick in the chat never moves the page.
- `lib/assistantSettings.ts`: `autoRunChoiceBody` is the one body that carries the Auto-run marker `auto_run_choice` (task 2305). Only the member's own Auto-run acts use it, through `setAutoRun` or the AI settings switch. `persistPatch` and `persist` strip it. Fence: `lib/assistantSettings.test.ts`.
- No file in `app/email/lib/` imports from `components/`.
- `ContactTrigger` (`components/ContactCard.tsx`) is a real `<button>`, so a row that holds one must be a div.
- `lib/sendCard.ts` (shared): the server classes each person, and the card only draws it. A send card needs a ticked To row (`sendCanGo`). Fence: `lib/sendCard.test.ts`.

### Shell and shared UI
- `components/EmptyState.tsx`: THE empty-state box. It has three states: filtered, empty, and no-permission, whose CTA is disabled rather than hidden and gives its reason as text.
- `components/board/`: THE Kanban lane. Projects, My Tasks and CRM draw lanes with `BoardColumn` and cards with `TaskCardShell`. The hue comes from `statusAccent` only, as a chip, never a stripe. Add a new board to `BOARDS` in `lib/boards.test.ts` in the same PR.
- `components/studio/StudioGallery.tsx`: the Gallery block of Studio (STU-D19a). `lib/studio/galleryModel.ts` holds its rules. A card gets an image address only after the observer saw it. ⚠️ Only the sample door has `fileAddress`. The real door gets none until D24 serves a file. Fences: `galleryModel.test.ts`, `StudioGallery.test.ts`, `realDoor.test.ts`.
- `components/LayoutBoundary.tsx`: THE error boundary, mounted per layout around the untrusted part. ⚠️ Retry re-mounts by bumping a key, and `caught()` returns ONLY `error`. Fence: `lib/layoutBoundary.test.ts`. Containment of a throwing child is a review check.
- `components/ContextMenu.tsx`: THE right-click menu, flat, with no flyout submenus. The copy in `EmailList.tsx` is a recorded exemption, and `lib/sharedTaskUi.test.ts` fences a fourth.
- `components/AppShell.tsx`: the responsive shell. No ancestor of the shell scrolls. Do not call `scrollIntoView` in the email app, the shell or the chat. Use `revealWithin` or `scrollToEnd` from `lib/scrollWithin.ts`. Fence: `lib/scrollWithin.test.ts`.
- `lib/nav.ts`: `visibleSections(allowedFeatures)` drops panes the member cannot reach.
- `lib/shell/`: `needs.ts`, `feed.ts` and `feedState.ts` are the one browser clients of their routes. ⚠️ An account switch never clears the read cache. Fences: `feed.test.ts`, `accountSwitchLeave.test.ts`.
- `lib/shell/reminderOpen.ts`: a reminder link (`/chat?reminder=<id>`, RM-4). It is the one client of `/reminder-open` and of the reminder chips. The server builds every word, and the body holds the id only. No chip calls `/promote`. Fence: `app/chat/reminderOpen.test.ts`.
  - The Calendar (RM-5) closes and opens a reminder through its `runReminderAct`, and reads `refusalWords` from it. Do not add a second client of `/resolve` or `/reopen`. Fence: `app/calendar/lib/reminders.test.ts`.
- `lib/shell/myDayPeek.ts` + `useMyDayPeek.tsx`: THE panel on My Day (PK-1, D213, behind `NEXT_PUBLIC_MY_DAY_PEEK`). A plain click on a task row opens the task there, and the path stays `/`. A later kind adds one row to `PEEK_KINDS`. A part that goes to a row's link in code calls `useMyDayGo` (`myDayGo.ts`), never `router.push`. `MyDayPeekPanel.tsx` hosts Projects' `TaskPanel` in the record card (`components/CardPanel.tsx`), and draws no task view and no frame of its own. Fence: `myDayPeek.test.ts`.
- `app/projects/lib/useTaskById.ts`: THE loader of a task card that starts from an id. My Tasks' detail and My Day's panel read through it. Fence: `useTaskById.test.ts`.
- `lib/shell/navNeeds.ts`: the sidebar row counts. Do not add a second fetch of `/api/shell/needs` or a second poll (`joinNeedsPoll`). Fence: `navNeeds.test.ts`.
- `lib/shell/presets.ts` + `shellPrefs.ts`: a star never grants, because `starredHrefs` picks only from `visibleSections`. `shellPrefs.ts` is the one client of `/api/auth/me/shell`. Its read is the one writer of the four facts of the server: `guide` (`setGuideAllowed`), `module_runs` (`useModuleRunsOn`, STU-Q15a), `skill_offer` (`useSkillOfferOn`, TOF-1d) and `chat_pin` (`useChatPinOn`, CO-11). A missing field reads as off. `/studio` passes `module_runs` to `studioLibraryView`, which hides the Module Studio tab while it is off. Fences: `presets.test.ts`, `shellPrefs.test.ts`, `lib/studio/library.test.ts`.
- `lib/shell/chatHistory.ts` + `SessionPicker.tsx`: the chat list (CO-0). `chatGroups` puts the pinned chats first under "Pinned", newest pin first (CO-11), and each other chat in its day group. `isPinned` is the one rule: a pin, and no archive. The list shows Pin and Unpin only with `pinsOn` and an `onPin`, so the chat list of Artifacts shows none. `sessions.ts` `setSessionPinned` is the one client of `/api/chat/sessions/{id}/pin`. It puts the mark back on a refusal. The dock draws the header pin on a desktop. On a phone with the chat-first flag, it puts the pin in the chat's "…" control. Fences: `chatHistory.test.ts`, `sessionPicker.test.ts`, `sessionsPin.test.ts`.
- `lib/centers.ts`: THE Center registry. A slug here needs its feature in `acb_auth.permissions.FEATURES` (checklist: `department_centers.md` §2). Fences: `tests/unit/test_org_access_control.py`, `lib/centers.test.ts`.
- `components/ControlLink.tsx` + `lib/controlLink.ts`: THE clickable thing that is also a real link. It goes in the title CELL, never around a row, and it stops propagation. Use a plain `<a>`, never `next/link`. Fence: `lib/controlLink.test.ts`.
- `components/ui/Modal.tsx`: THE dialog primitive, and the only file allowed to import `@base-ui/react` (conformance rule 8). ⚠️ It is strictly CONTROLLED and holds no open state. Fences: `conformance.test.ts`, `e2e/modal.spec.ts`.
  - ⚠️ `app/email/components/automation/ui.tsx` holds a second `Modal`. Do not add a consumer to it.
- `lib/outsideClick.ts`: THE outside-click walker for a popover not built on the substrate. A new popover uses it, never a hand-rolled `contains()`. Fence: `lib/outsideClick.test.ts`.
- `components/ui/SelectButton.tsx` `claimEscape`: an open list takes its own Escape, so one key closes one thing (task 2299). The panel and the dialog around it stay open. `TagPicker` calls it too. Fences: `SelectButton.test.ts`, `e2e/projects-select-escape.spec.ts`.
- `components/AgentChat.tsx`: the main chat. `lib/tierRouting.ts` holds every rule of the model picker. Fences: `AgentChat.picker.test.ts`, `lib/tierRouting.test.ts`.
- `components/ChatErrorCard.tsx` `AiRestingCardView`: the card of the run error `ai_unavailable` (AO-3, `chat_failure_modes.md` §4.8a). It draws `AiRestingArt.tsx`, our own sad elephant in tokens only, and one "Try again" that re-sends once (`retryOnce`). Its words name no vendor, tier or credits, and it has no raw-text fold. `lib/assistantCheckpoint.ts` `checkpointIsEmpty` saves no row for a turn of labels alone. Fences: `components/aiRestingCard.test.ts`, `lib/assistantCheckpoint.test.ts`.
  - `answer_cap` (RUN-CEIL-1, `chat_failure_modes.md` §4.8b): the reply stays above the notice (`lib/chatTurnFailure.ts`), and Continue sends "Continue" with no `resume` flag (`lib/chatRetry.ts`). Fence: `lib/answerCap.test.ts`.
- `components/VoiceInputButton.tsx`: the mic of the chat composer (VOX-1). `lib/voiceDictation.ts` holds its rules, and `hooks/useVoiceDictation.ts` runs them. `lib/audioCapture.ts` is the one browser seam for the microphone, and Notes re-exports `listMicrophones` from it. The clip is 16 kHz mono WAV from the Web Audio API, never MediaRecorder. The transcript goes in the box, and the chat never sends it by itself. Fences: `lib/voiceDictation.test.ts`, `lib/audioCapture.test.ts`, `lib/chatAttachments.test.ts`.
- `components/ui/EntityPill.tsx`: a chat pill links only on exactly one match.
- `components/genUITemplates.tsx` `ReportView`: THE report renderer, in the chat card, the side panel, the file viewer and `/artifacts`. A report adds no second chart, table or board. Fences: `lib/report.test.ts`, `components/reportView.test.ts`.
- `lib/chatMemorySave.ts`: `AgentChat` saves on unmount only the default agent's turns, by each turn's own author stamp. `isDefaultAgent` holds the one alias list. Fence: `lib/chatMemorySave.test.ts`.

### CRM (`app/crm/`)
The native CRM (spec `crm_app.md` §5). Everything server-shaped is pure and lives in `lib/`, each file unit-tested, and `components/` is composition only. Three rules here were learned by breaking them:
1. **Every list filter, `sort` and `dir` included, lives in `CrmView` and therefore in the URL.**
2. **A write re-reads what is on screen, whatever the response was** (`refreshCollection()`). Each write in `lib/api.ts` calls `invalidate("crm:")`, also on a refusal.
3. **A post-write re-read carries the filters the view was loaded with.**
- A non-collection tab (`settings`, `reports`) must join `NON_ENTITY_TABS`, the `page.tsx` branch chain, the load effect and `refreshCollection()`. `isEntity()` is the guard. `store.test.ts` pins which request each write issues.
- The reports surface computes nothing. Weighted ₹ is never recomputed from `lane.rows`, and `tests/fixtures/crm_weighted_parity.json` holds `board.ts` to the gateway SQL.
- Every CRM dialog is a `Modal` or a `ConfirmDialog`. `components/SetupHub.tsx` is the ONE place where the setup changes. An in-app `<a href>` calls `pushOnPlainClick`, never `next/link` (`lib/history.test.ts`).
- The names of the record types come from `GET /crm/mode` in both modes (CRM-Z10g). `lib/recordNames.ts` holds the rules of "Record names". ⚠️ `useRecordNames` keeps its own key, and a failed read stays a failure. Empty boxes after a failed read would let a Save clear the stored names. Fence: `components/crmZ10g.test.ts`.
- The switch from Zoho (CRM-Z10b) keeps its steps in `lib/cutoverSwitch.ts`, and `CutoverDialog` draws them. The card holds the dialog, so a change of mode does not close it. `tests/fixtures/crm_cutover_board_order.json` holds the board to the gateway's fold. Fences: `lib/cutoverSwitch.test.ts`, `components/crmZ10b.test.ts`.
- ⚠️ Two switches, two names (D133, amended 2026-10-29): "Switch to Metorite, keep the Zoho records" and "Switch to Metorite, start empty". Both labels live in `lib/setup.ts`, and the files of the cutover import them. With `can_switch`, the cutover card shows both, and the hub leaves its start-empty copy out (`switchesInCard`). Fences: `components/crmZ10b.test.ts`, `components/crmX0.test.ts`.
- A saved-view chip shows a count only when its request sends each filter of the view (CRM-UI-3). `lib/viewCounts.ts` holds that rule, so a new view filter needs its line there. `src/lib/savedViews/counts.ts` bounds the reads for each app. `call` in `lib/api.ts` reads the counts again after a write. The store and `ModuleList` do so after each read of the list or board on screen (`recountAfterListRead`). A new read path of the screen needs that call. Fence: `components/crmUI3.test.ts`.
- The CRM Home (`home/page.tsx`, AH-5) is its own route. Each move from it opens `/crm`, so it uses the Next router under the `crm-router-allowed` marker of `lib/history.test.ts`.
- A deal filter of a CRM Home link (`?state=`, `?closed_from=`, `?closed_to=`) is not a `RANGE_KEYS` entry, because a saved view refuses it. `listOnly` in `lib/urlState.ts` keeps such a list off the board and off the remembered pipeline. Fence: `lib/crmHome.test.ts`.
- The value groups of the lead source (CRX 2b, `crm_complete.md` §5). `lib/valueGroups.ts` holds the calls, the words and the Undo of each write, and `components/ValueGroupsCard.tsx` draws them in CRM settings. `value_groups` of `GET /crm/mode` turns them on. ⚠️ `lead_source` is a fixed column, so `withLeadSource` adds it to the definitions that `pruneFilters` checks. ⚠️ The URL and a saved view hold a token (`groupToken`, `valueToken`) and never a name alone, because an admin can rename a group. `leadSourceDef` keeps each choice that the view holds, and it says when a group is gone. A token holds no comma, because the URL reads one as "or". A group keeps its id through a delete and its Undo (`restoreGroup`). Fence: `components/crmValueGroups.test.ts`.
- The targets (CRX 9c, `crm_complete.md` §15). `lib/targets.ts` holds the calls, the words, the Undo of a write and the tiles. `components/TargetsCard.tsx` draws them in CRM settings for an admin. `targets` of `GET /crm/mode` turns them on. The sentence of the Home says the `targets` key of `GET /crm/home`, so the four number tiles stay (`HOME_LIMITS.numbers`). "By owner" gets a Target column only with the flag. The server sends each number and decides who reads a line. Fence: `components/crmTargets.test.ts`.
- Fences: the `components/crm*.test.ts` files. `components/crmX4.test.ts` fails a raw `<input>`, `<textarea>` or `<select>`.

### Company map (`app/company-map/`)
The sales stretch of the Company map (MAP-2, `proactive_agent.md` §13.10). The pane is `preview`, and the gateway gates it on `COMPANY_MAP_ORGS`.
- `lib/companyMap.ts` holds the spec of the canvas, the order of "Where to look first" and each word. The page computes no figure. `lib/api.ts` is the one client, through `call`, the one seam of the CRM client.
- The canvas draws through the app kind `valueflow` of `lib/charts/kinds.mjs`, and never through an SVG of its own. A part takes its colour from `hashSlot` of its key, never from its rank.
- ⚠️ A leak of a count has no value field, and it draws no band (MAP-Q3). "Ask Mira about this" calls `openAssistant` with a `draft`, so nothing sends.
- Fences: `lib/companyMap.test.ts`, `components/CompanyMap.test.tsx` and the `valueflow` cases of `lib/charts/charts.test.ts`.

### Knowledge (`app/knowledge/`)
The Knowledge app (spec `knowledge_base.md` §11.1 and §21). Only the first `GET /knowledge/spaces` decides the phase.
- `highlight` returns text parts and never HTML. Each write calls `invalidate("knowledge/")`.
- `lib/editor/schema.ts` is the one schema list and `lib/editor/markdown.ts` the one Markdown manager. Do not load the `Markdown` extension of `@tiptap/markdown` in an editor. `body_md` stays Markdown.
- Every way out of a dirty page asks through `requestLeave`. A file adapted from Docmost carries the `Adapted from Docmost` header and a line in `THIRD_PARTY_NOTICES.md` (D107).
- Fences: `lib/**/*.test.ts`, `tests/unit/test_kb_editor_golden.py`, `tests/unit/test_third_party_notices.py`.

### Team chats (`app/team-chats/`)
The messages of a company's groups (spec `team_chats.md` §7.5 and §8). The pane is `preview`, and the gateway gates it on `TEAM_CHATS_ORGS`.
- `layout.tsx` draws the whole app, and the two pages draw nothing. So a change of group keeps the list.
- `lib/api.ts` is the one client, and `lib/words.ts` holds each sentence. The page never shows the sentence of the server. A new code of the contract needs a sentence. Fence: `lib/words.test.ts`, which reads the codes from the spec.
- ⚠️ No message leaves the screen. No file writes to a store of the browser, to a log or to the title of the page. The words of a search go in a POST body. Only the list goes through `dataCache`. Fence: `lib/api.test.ts`.
- ⚠️ A 404 of the flag holds no code, and a 404 of a group holds `no_chat`. `codeOf` sorts them. An answer of `closesGroup` takes the messages off the screen.
- ⚠️ An idle page must not keep messages that a person may not read. `lib/listPoll.ts` reads the list again each minute, and when the tab comes back. Fences: `lib/listPoll.test.ts`, `e2e/team-chats.spec.ts`.
- ⚠️ A newer file of a group sends no time zone. The server takes the zone of the last file, and another one doubles the history.
- ⚠️ A change of the people sends only what the admin changed (`peopleChange`), never the whole list.
- `lib/dialog.ts` holds the steps of the upload. While a file is held or sent, a press outside does not close the dialog. Fence: `lib/dialog.test.ts`.

### Tasks and Projects
- `app/tasks/` -- My Tasks (spec `task_manager_app.md`), a projection of the same product as `/projects`. The detail surface is DOCKED on desktop.
  - `openFocus` sets `selectedItemId` and `focusedItemId`. A new full-width surface docks a pane or leaves the overlay store-driven, or its rows become dead clicks.
  - A shared interaction lives once in `lib/` (`selection.ts`, `cursor.ts`, `statusAccent.ts`, `boardDrop.ts`), and `lib/sharedTaskUi.test.ts` fails a second copy.
  - Selection is unconditional, and `selectMode` is derived. Do not gate an affordance on it again. Fence: `selectionParity.test.ts`.
- `app/projects/` -- Projects (spec `project_management_app.md`), the canonical task surface (D-PM-6).
  - Single-source modules: `lib/grouping.ts` (`viewDivergence`), `lib/shownFields.ts`, `lib/commands.ts`, `lib/panelMode.ts`, `lib/taskMenu.ts`, `lib/rowState.ts`, `lib/pagedPicker.ts`.
  - `lib/taskMenu.ts` and `lib/commands.ts` stay disjoint in both directions (`taskMenu.test.ts`).
  - `lib/statusSetCopy.ts` holds every sentence about a status set (WS-42 PST-1). No component builds one, and no sentence uses a possessive of a name. Fences: `statusSetCopy.test.ts`, `projectsSettings.test.ts`.
  - The Backlog canvas (WS-39 SP-3a, `project_management_app.md` §13.6 row SP-3a). `lib/viewTabs.ts::canvasesFor` is the one answer of which canvases a node offers. The tab row, the toolbar, the phone sheet and the palette read it. The Backlog shows only on a Sprints node, and a 404 of the cycle list hides it (`backlogOffered`). `lib/backlogCanvas.ts` holds every rule of the canvas: the order, the counts, the move, the Undo entry and the phone rule. A move records its Undo through `taskUndo.registerUndoStep` and the one undo stack. `lib/workStyle.ts` holds the five styles, and `test_project_work_style.py` holds it equal to `core.WORK_STYLES`. Fences: `lib/viewTabs.test.ts`, `components/ViewTabs.test.ts`, `lib/backlogCanvas.test.ts`.
  - The Agents map is calm (AMR-5c, `agent_coordination.md` §3.12.8). A map card takes its edge from `mapEdge` in `lib/agentLenses.ts`, so no map card draws the moving `live` edge. A working card says "Working" in line 1 (`HeadAge`). Item 2, one trunk for idle lanes, is not built: it waits on a design decision of metorite-78. The canvas takes `TOKEN_FLOW_THROUGH` of `workflows/lib/canvasLook.ts`, so light mode keeps the member accent. ⚠️ Do not name a state by colour alone. Fence: `components/AgentCalm.test.ts`.
  - `lib/agentLines.ts` holds the arrows of the Agents map (AMR-12, `agent_coordination.md` §3.12.17). It holds the one head (`arrowHead`), the declared handles (`nodeHandles`) and the route of a line. `layoutGraph` computes each route, and `AgentGraphLens.tsx` only draws its points. ⚠️ Do not give a head `markerUnits="strokeWidth"`, and do not drop the declared handles of a node (task 4340). Fence: `lib/agentLines.test.ts`.
  - `namedMachines` in `lib/agentTree.ts` is the one count of machines on the Agents map (AMR-20c, `agent_coordination.md` §3.12.13 rule 3). It counts the distinct named hosts of the sessions. One host name is one machine (`hostNameKey`), and the kind and the source choose only the icon and the tip. ⚠️ A merged machine reads "checked" only when every session of the name is checked. ⚠️ Do not count the machine nodes of "Group by machine". The strip, its Health line, the person rollup, the phone outline and the details dock read this helper. The old map of SW-106 keeps its own key (`machineKey`). Fence: `lib/agentTree.test.ts`.
  - "Group by machine" on the Agents map is ON by default (AMR-20d, owner, 2026-11-30, `agent_coordination.md` §3.12.18 rule 5). `readByMachine` and `writeByMachine` in `lib/agentMapLayout.ts` keep the choice for each account, as Map or List is kept, and `clearMapLayouts` clears both at sign-out. A kept OFF wins. The canvas, the List and the phone outline read the one choice. Do not add a second store of it. "Machine not named" shows `noMachineHint` of `lib/agentTree.ts`. Fences: `lib/agentMapLayout.test.ts`, `components/AgentLensesLayout.test.ts`.
  - With "Group by machine", each agent stands under the machine node of its OWN host (AMR-20d, owner, 2026-11-30, §3.12.13 rule 2). `hostUnits` in `lib/agentTree.ts` is the one rule. An orchestrator holds only its lanes of the same host. A lane on another host keeps its dispatch line to its orchestrator. ⚠️ Do not hang a lane under the machine of its orchestrator. A team draws its frame only when all its members stand under one machine node (`unitFramed`). A head with no frame shows the topology chip on its card. It says its lanes on other machines (`apart` on the orch node, `teamSpread` for the dock). With the machine level, a dispatch line joins two drawn agent cards only: a folded machine draws no line for its hidden agents. A machine node and a machine row open the machine card of that person (`machineNodeSelection`). Fence: `lib/agentTree.test.ts` (`AMR-20d: every agent stands under the machine of its own host`).
  - `lib/sessionRelease.ts` holds the rule and the words of "Release all runs" in the details of a session on the Agents map (WS-MCP SW-62 item 4). `releaseOffered` shows it only when the `session=` read says `can_release` and no open run works. A 409 for runs that wait on a person becomes a second question in the same `ConfirmDialog`. `releaseAftermath` decides what follows: a success toast only when a run was released, and a new read of the map after each release or failure. `components/AgentSessionRelease.tsx` only draws it. Fence: `lib/sessionRelease.test.ts`.
  - `lib/projectUpdateLine.ts` is the one rule of the line of the newest project update on the Overview (WS-39 LP-1a), and `components/ProjectUpdateLine.tsx` only draws it. The hue of a health comes from `statusAccent.PROJECT_HEALTHS` only. The update comes with the node summary (`summary.latest_update`), so the line draws with the roll-up and moves nothing. With `PROJECTS_UPDATES_ORGS` off the key is absent, and the line draws nothing and keeps no space. The text is a button that opens the whole update in place. The opened text draws with `MarkdownBody` and the props of a task comment, and never with a second renderer. Fence: `lib/projectUpdateLine.test.ts`.

### Settings, identity and access
- `app/settings/billing/` -- Settings → Billing (spec `subscription_console.md`). `Checkout.tsx` mounts only inside `data.purchaseEnabled`.
  - ⚠️ The BFF is the ONLY gate. `app/api/billing/_purchase.ts::requirePurchaser()` checks `billing:purchase` and compares the caller's org with the key's org, before the Console is touched. Fence: `checkout.test.ts`.
  - ⚠️ The browser never names a price and sums no basket. The order proxy rebuilds the body as slug and quantity.
  - Re-read the order before and after every act. An upstream 401 becomes a 502. `lib/manage.ts` holds no seat arithmetic.
  - 🔎 Known-open finding: any signed-in member can reach `GET /api/billing/summary`.
- `app/settings/organization/` -- the roster, invites, requests and seats (`app/settings/members/` now redirects there, except `[email]`).
  - ⚠️ A failed requests fetch is never swallowed into `[]`. A decision re-reads the list on every response, refusals included.
  - `lib/selfGuard.ts` (`rowActions`) is the one place that decides what a row offers, and it is presentation only. The type-to-confirm rule lives in `lib/confirmPurge.ts`, never inline.
  - An admin sees mailbox counts and never mail (D-EM-4). Fences: `selfGuard.test.ts`, `confirmPurge.test.ts`, `lib/emailConnections.test.ts`, `tests/unit/test_admin_member_purge.py`.
- `lib/access.ts`, `AccessProvider.tsx` and `AccessGate.tsx` are presentation only, and `lib/access.ts` does not re-implement wildcard matching. The gateway re-authorizes every request.
- `components/OrgLinkGate.tsx` + `lib/orgLink.ts`: a copied link carries `?org=<uuid>`, never `?account=`. `decideOrgLink` is the one rule. Fence: `lib/orgLink.test.ts`.
- `lib/gateway.ts`: THE gateway proxy helper (`gatewayHeaders`, `proxyToGateway`, `headersActingAs`). New routes use it.
- `app/api/email/oauth/[provider]/authorize/route.ts`: the mailbox-connect navigation target. It calls the gateway with `redirect: "manual"`, re-issues the `Location` and drops `user_email`. Keep it a sibling of the catch-all. `bounce.ts` builds each failure query. Fences: `tests/unit/test_email_oauth_authorize_wiring.py`, `route.test.ts`.
- `app/integrations/` and `app/connect/authorize/`: each BFF write refuses a `Sec-Fetch-Site` that is not `same-origin`, never follows a gateway redirect, and builds no URL. `/connect/*` carries `frame-ancestors 'none'`. Fences: their `*.test.ts` files and `relay.test.ts`.
  - ⚠️ The consent page skips its form only for the gateway's exact `first_party` answer with an `https` redirect (`isContinueView`, D-EA-11). It never trusts a client by its name or host. Every screen it draws keeps the approve gate. Fences: `consent.test.ts`, `e2e/connect-authorize.spec.ts`.
- `lib/studio/dataDoor.tsx` `run(action, args, opts)`: `opts.view` is the id of the form view that sends its submit (STU-E3-2a). Only a form view of `AppFrame` passes it (`viewBlocks` puts `view` on each form block). A dialog (`StudioFormDialog` takes no `view`), a row action and a board move send none. `realDoor.ts` sends it as `X-Studio-View`, and `lib/gateway.ts` `studioDirectHeaders` signs it into a `v2` proof for a same-origin POST to an action route only. Fences: `realDoor.test.ts`, `formModel.test.ts`, `StudioLogicForm.test.tsx`, `lib/gateway.test.ts`, `app/api/studio/[[...path]]/route.test.ts`.
- `lib/studio/floorView.ts`: THE floor view of a Studio app (STU-D23a), `?floor=1`. The key belongs to the viewer, so `usePageState` never owns it. `StudioAppFrame` sets `data-floor` on its root, and the `pointer-coarse` variant of `globals.css` matches inside that root. It signs nobody in. Fences: `floorView.test.ts`, `package-preview/AppFrame.test.ts`, `theme/floorTouch.test.ts`.
  - `lib/floorContext.ts` (STU-D23a-2): `StudioAppFrame` gives `FloorContext`. `Modal` reads it and sets `data-floor` on its popup, the one other setter. The back link of `AppTopBar` and the cell edit button of `DataGrid` add their `pointer-coarse:` size only when it is true, so no other page changes. `floorPages` gives the page picker of the floor view. Fences: `components/ui/modalFloor.test.ts`, `StudioAppFrame.test.ts`, `StudioTable.test.ts`.
- `lib/studio/bulkAction.ts` + `components/studio/StudioBulkBar.tsx`: THE bulk bar of a Studio table (STU-LY-2b). Only an action that the page names in `bulk` runs, once for each record through the door. Add no batch call. Fences: `bulkAction.test.ts`, `StudioBulkBar.test.ts`.
- `components/studio/CustomScreen.tsx`: THE code block of a Studio page (STU-L1a, dark behind `NEXT_PUBLIC_STUDIO_CODE_SCREENS`). It compiles a screen in a worker of the browser (`lib/studio/screenCompile.ts`), never on a server route. It runs the screen in the one frame of `SandboxedHtml` with the kind `screen`. Each call of the screen goes through `useCcBridge` with `screenDispatcher`, never through a second broker. `npm run build:screen` writes the runtime asset to `public/studio/screen/`. Fences: `lib/studio/customScreenFrame.test.ts`, `screenCompile.test.ts` and `e2e/studio-custom-screen.spec.ts`.
  - ⚠️ STU-L1e (task 6191, dark behind the fact `studio_screen_click_writes`): a real click on Save stores an object create or update at once. The proof is the parent's own `navigator.userActivation` (`parentActivation`, which fails closed), never `hasActivation` and never a stamp of the frame. `pageClickGate` is the ONE gate of the page: one write for each activation, stamped at the mount and at the end of each card. Fence: `app/build/apps/lib/ccBridge.test.ts`.
- `lib/studio/returnPath.ts`: `safeStudioReturn` is THE guard of a `return` path back to Studio (WS-STU I8a). It passes a path of this site under `/studio/` only. The Add MCP form of `app/integrations/` returns through it. `lib/studio/connect.ts` builds Connect from the server's `setup_href`, and `components/studio/ConnectSheet.tsx` draws the lines and the sheet. Studio imports no part of the console. Fences: `lib/studio/connect.test.ts`, `components/studio/ConnectSheet.test.ts`, `app/integrations/components/mcpConnect.test.ts`.
- `lib/studio/outsideKit/screenCheck.ts` + `scripts/build-studio-kit.mjs`: THE compile of `npm run check` in the outside kit (STU-STORE-3, task 5574). It calls `compileWithEsbuild` and the compile map of `draftScreens.ts`, so the kit holds no second policy. The script bundles it as `check/screen-compile.mjs`, and it writes `screen_imports.json` from `screenCompile.ts`. ⚠️ A change of `SCREEN_VENDOR_IMPORTS` or of `screenCompile.ts` needs `node scripts/build-studio-kit.mjs`. Fences: `kitFiles.test.ts`, `screenCheck.test.ts`, `tests/unit/test_studio_outside_kit.py`.
- `lib/push.ts` + `public/sw.js`: web push. The ONE switch is the gateway's `WEB_PUSH_ENABLED`, with no build-time flag. `enablePush` is the one caller of `Notification.requestPermission`.
  - Every sign-out path calls `forgetThisDevice()` before `signOut`. Never pass the lenient `fetchAccounts` to `otherAccountsStay`. Fence: `lib/push.test.ts`.
- `proxy.ts`: route protection, and ⚠️ THE ONLY READER OF THE REQUEST HOST in this tier. Fence: `lib/subdomain.test.ts`.
- `lib/subdomain.ts`: per-tenant hostnames, the pure half. `RESERVED_LABELS` is canonical, and the gateway's `routes/signup.py` holds the same set (`tests/unit/test_subdomain_host_vocabulary.py`).
  - The signed-out path does NO LOOKUP and redirects to `app.<domain>`. Nothing here binds a tenant. Fence: `subdomain.test.ts`.
  - It ships dark behind `SUBDOMAIN_WORKSPACE_ENABLED`. The DNS, the certificate, the `AUTH_URL` pin and the flip are 🔴 OWNER-GATE.
- `auth.ts`: NextAuth v5 config. The `signIn` hop is gated by `CUSTOMER_CONSOLE_RESOLVE_ENABLED` (exact `"true"`), never by `CUSTOMER_CONSOLE_URL`. Never read `CUSTOMER_CONSOLE_DEPLOYMENT_KEY` here.
  - `SELF_SERVE_SIGNUP_ENABLED` admits an org-less session only on `signup_eligible === true`, never on the `AccessDenied` code. Flipping either flag live is 🔴 OWNER-GATE.
  - Never separate `session: { strategy: "jwt" }` from `adapter:`. Fences: `app/signin/signin.test.ts`, `tests/unit/test_deployment_resolve_cache.py`.
- `lib/emailOtpAdapter.ts` + `app/signin/code/`: the Auth.js adapter for email OTP. ⚠️ The adapter contains no database. Its behaviour lives in `lib/emailOtp.ts` (`emailOtpAdapterOver`).
  - The adapter is stateless-transparent, and `getUserByEmail` is `NO_STORED_USER` by reference. The code page decides nothing (`codeEntryState`).
  - Fences: `lib/emailOtpAdapter.test.ts`, `lib/emailOtp.test.ts`, `app/signin/code/code.test.ts`.
- `app/signup/` + `app/api/signup/route.ts`: the self-serve form. It redirects to `/signin` while `SELF_SERVE_SIGNUP_ENABLED` is not `"true"`. The hop forwards ONLY `{slug, display_name, registered_state, gstin}`. Fences: `signup.test.ts`, `tests/unit/test_signup_provision_route.py`.
- `app/workflows/` streams a run through its own SSE relay, because the catch-all buffers bodies. `app/api/agent/chat/route.ts` sends all agents through `/agent/run/stream`.
  - `app/workflows/lib/editorPhone.ts` holds the layout rules of the editor (E7a, E7e). `layoutFor` gives the phone layout on a phone, and in an editor box narrower than `WIDE_EDITOR_MIN_PX`. From that width up, the desktop tree stays the same byte for byte. `lib/editorSelection.ts` holds the rule of the inspector. ⚠️ Pass React Flow one stable `onSelectionChange`, never an inline arrow. Fences: `editorPhone.test.ts`, `editorSelection.test.ts`, `components/paneFill.test.tsx`, `components/phoneChrome.test.tsx`.
  - `app/workflows/lib/humanStep.ts` holds the rules of the human step form (WFC-4a-1), and `HumanStepForm.tsx` only draws them. The form writes `assignee`, `title` and `description` only, and refuses `{{`. Each type of `graph.NODE_TYPES` needs an icon and a label in `lib/nodeVisuals.ts`. Fences: `lib/humanStep.test.ts`, `lib/nodeTypes.test.ts`, `components/NodePalette.test.tsx`, `components/NodeInspector.test.tsx`.
  - `app/workflows/lib/studioWrite.ts` holds the rules of the Studio write form (WFC-4a-2a, WFC-4a-2b-1), and `StudioWriteForm.tsx` only draws them. Only the owner of the workflow gets the form. A create holds no `record_id`. The record picker reads through a door of the read actions only (`readActions`), and the form never calls `.run(`. An update writes only the fields that the owner added. No title or value of a record goes into the config. Fences: `lib/studioWrite.test.ts`, `components/StudioWriteForm.test.tsx`, `tests/unit/test_workflows_node_offer.py`.
  - ⚠️ No node id is `trigger` or `vars`. The engine keeps them as the roots of its state, and Validate refuses them. `app/workflows/lib/triggerId.ts` gives the first node of a new workflow its id (`start`), and the editor renames an old `trigger` node on load. Fences: `lib/triggerId.test.ts`, `tests/unit/test_workflows_editor_first_node.py`.

## Conventions
- Next.js App Router, SSE streaming for chat, AG-UI translation in route.ts
- Microsoft Entra ID SSO (NextAuth v5) restricted to org domain
- Route protection through proxy.ts (auth-gated when Entra ID credentials are set)
- Identity chain: NextAuth session → X-User-Email / X-User-Role headers → gateway UserContext
- Role resolution: DB-backed org roles and per-user overrides, resolved server-side per request by the gateway (spec: `org_access_control.md`). Permissions are deliberately NOT put in the NextAuth JWT, because a JWT outlives an access change.
- All API routes that proxy to gateway forward user identity headers alongside Bearer token
- ⚠️ A `[...path]` proxy that serves a non-JSON route forwards the gateway's own content type and `Content-Disposition`. It reads `res.arrayBuffer()`, never `res.text()`, which strips a BOM. Fence: `lib/export.test.ts`.
- Agent-generated files (artefacts) are proxied through /api/agent/workspace/{sessionId}/file?path=
- Agents SHOULD write generated files to .tmp/ or outputs/ for discoverability
- **Design System**: ALL UI must follow `control_plane/DESIGN_SYSTEM.md`. Use shared components from `src/components/`, never ad-hoc tab bars, filter pills or page headers. Use semantic color tokens from `globals.css`, never arbitrary hex values.

## Thinking timeline (VS Code parity)
- ThinkingContainer.tsx renders reasoning and tool calls as ONE timeline, ordered by `ToolEvent.reasoningCutoff`.
- Restore paths split reasoning on "\n---\n" WITHOUT filter(Boolean). Keep the split and the fold logic in step across useAgentChat.ts and route.ts.

## Responsive / mobile layout
- AppShell picks the layout from useViewMode(): mobile at 767px or less, desktop otherwise.
- ⚠️ **The drawer holds a SNAPSHOT.** A page whose sheet reads local state must re-inject it when that state changes. Dismissing the drawer from outside must clear the state that says which sheet is open (see `app/projects/page.tsx`).
- **Adding an app to the bottom bar** is two additive edits in `AppShell.tsx`, never an edit inside another app's branch. The `cc-mobile-nav` detail strings agree by convention only, so a typo is a dead tab.

## Artifact rendering
- MarkdownMessage resolves relative image paths through the workspace proxy. ArtifactCard, ArtifactViewerModal and ArtifactSidebar show the files.
- A `.report.json` file draws with `ReportView` in every viewer. Its PDF is the file beside it, never a conversion.

## Verification
- npm run dev starts on port 3001
- Chat UI connects to gateway at localhost:8000
- `npx tsc --noEmit && npx vitest run` in `control_plane`

## Identity — the BFF is not optional, it is where identity comes from

Contract: `project-docs/specs/user_management_contract.md` (eleven rules). Two
rules bind every page in this app, and a third arrives with WS-29: **R11, never
take the acting tenant from input.** The tenant rides the authenticated session.
A subdomain is a *lookup to be verified against the session*, never an assertion
to be trusted. See `saas_multitenancy.md` §1.5.

**Never point the browser at the gateway.** A top-level navigation to
`api.metorite.com` carries **no** Bearer and **no** `X-User-Email`. Session
cookies live on the workbench origin, and a navigation cannot add headers.

A flow that needs a real navigation (OAuth consent, a provider redirect, a
download) gets a route under `src/app/api/**`. That route authenticates, calls
the gateway with `gatewayHeaders()` from `src/lib/gateway.ts`, and re-issues the
redirect itself. Read that file's "THE RULE" comment first.
`gatewayHeaders()` needs a person and throws without one. `serviceHeaders()` is
bearer-only and takes a written reason.

⚠️ **A `fetch` through the `[...path]` catch-all cannot replace it** for a
redirecting route. The catch-all *follows* the redirect server-side and returns
the provider's consent page as HTML instead of navigating to it.

**Hiding a control is a courtesy, not a boundary** (`lib/access.ts` says so).
Ship the server-side refusal first, then hide the button. A refusal must surface
in the UI and re-read the list. Why: a control that silently no-ops reads as broken,
and a stale row after a 409 reads as success.

## HITL (Human-in-the-Loop)
- ConfirmationCard.tsx — Approve/Reject prompt for agent confirmation requests
- `lib/cardOutcomes.ts` — THE leads of the card outcomes (HRD-7). The server writes each text from `ask_tools.CARD_OUTCOMES`, and a card file reads the outcome with `cardOutcomeOf`. Each outcome that did nothing draws the chip of before: "Cancelled" in Projects and email, "Nothing changed" for no card in email. A card that the member's message closed keeps its own receipt, and a parked card is never "Cancelled". ⚠️ Each receipt and each step of the trail draws `memberLineOf(result)`: the second-person line of `CARD_OUTCOME_MEMBER_LINES` and the act, because the text of the table is for the model. Fences: `lib/cardOutcomes.test.ts`, `tests/unit/test_card_outcome_vocabulary.py`
- lib/bidi.ts — THE rule of the bidi controls in text that somebody else wrote. The forward chips of Email and the app request card read it. Do not write a second copy of the class
- AppRequestCard.tsx — THE card of an app request (MCP-P1b-1). Each value and each field name drops the bidi controls. A field of the agent never takes the key or the label of the Target or Version row. A body key such as `constructor` or `__proto__` draws a row, because `cardFields.ts` reads own keys only. Fences: `AppRequestCard.test.ts`, `app/api/agent-access/requests/relay.test.ts`
  - Each value of the call is a text node under the mark of the agent text. Never inner HTML or Markdown. The decision relay is same origin only.
  - Integrations, AI agents mounts it in the list "Waiting for you". That list draws no section when no request waits, and it says how many requests its 50 rows leave out. It is the last part of the view, so its arrival moves nothing.
  - The chat mounts it through `components/studio/StudioToolCards.tsx` (STU-B2c-2c), for each ask of a Studio record write. `lib/studio/studioCardState.ts` holds the rules of that card. A press posts the decision once, then sends ONE follow-up of fixed words and the request id through `openAssistant` with `joinOnly`. The dock puts it in the card's own chat, or marks it `lost`, and it never opens a fresh chat. The card says "Sent to the chat" only for the outcome `sent` of `consumeAsk`. An approved request that never ran shows "Tell the assistant", which sends the same words once. Mira never calls the decision route. Fences: `studioCardState.test.ts` and `StudioToolCards.test.ts`.
- `components/studio/StudioRecordsCard.tsx` — THE live records card of a Studio read in the chat (STU-F5a). `StudioToolCards` draws one card for each read of `studio_record_list`, after the approval cards. `lib/studio/recordsCard.ts` holds its rules. ⚠️ Its door is `cardDoor`, the read actions only, for every member, the owner too, because the BFF signs every same-origin POST to the action route. Never give a chat card a door that writes. A record write of Mira drops the reads of every live door (`announceAssistantWrite`, `isLiveDoorKey`), so the card reads again. A 403 draws no card. Fences: `StudioRecordsCard.test.ts`, `assistantWrites.test.ts`.
- `components/studio/SkillOfferCard.tsx` — THE skill offer of a finished chat turn (STU-F6a), "Save this as a skill?". It is dark behind `STUDIO_SKILL_OFFER_ORGS` (TOF-1d), which the shell read serves as `skill_offer` (`useSkillOfferOn` in `lib/shell/shellPrefs.ts`). `MessageBubble` mounts it once, under the action bar, so it moves no part of the turn. `lib/studio/skillOffer.ts` holds every rule, and the card only draws it. The offer needs a turn that ended, in a chat of one member on proof (`provenSolo`), from a prompt that the viewer typed. The dock form reads no room, so it gets no offer. It needs three or more calls, and each result holds the success mark of its tool at its fixed place (`SUCCESS_MARKS`). Each call maps to a catalog row through the `tool` of the row. A chat tool of the `tool` catalog source counts as a READ when its row is class A and its answer is no refusal and no entry of `NON_ANSWER_HEADS` (a weaker tier, TOF-1d). A write or a send never counts. A new mapped tool of another source gets no offer until its mark joins that list. The chat keeps the typed mark on the live message only (`ChatMessage.typed`), so a reloaded turn gets no offer. ⚠️ No tool argument and no tool result goes into the draft, except an id target of an allow-listed key. The text comes from the typed words (`skillDraft.ts`: a short name, a description, one numbered step for each call), and the actions are catalog ids. Each call is its own row. A turn that a saved skill matched gets no offer (`POST /api/studio/skills/match`). Save sends one `POST /api/studio/skills` with the name of the box, a private draft, and never publishes. A refusal shows member words through `skillErrors.placeOfFailure`. A refusal that the card cannot repair closes the offer, with a link to `/studio/skills/new`. Fences: `skillOffer.test.ts`, `SkillOfferCard.test.ts`.
- ElicitationCard.tsx — structured question card. It never blocks Submit without a reason (`submitBlockedReason` in `lib/elicitationAnswer.ts`). Fences: `lib/elicitationAnswer.test.ts`, `e2e/genui-option-picker.spec.ts`.
- A blocking card answers through `/api/agent/respond-input`. A 4xx sends the answer as a message, so it is never lost. Two 409s never send it again, because a resend would act twice: `answered_once` (HRD-16) and `card_act` (task 5642). A Send on a parked email card acts on that card once, and its line says "Sent 14:05" or one refusal (`lib/cardSend.ts`). No email card line reads "Approved". Fence: `lib/cardSend.test.ts`.
- The Email app's chat pane draws each card because it renders the shared `AgentChat` on `/agent/run/stream`. Do not give the pane a chat of its own. Fences: `app/email/components/emailPaneCards.test.ts`, `e2e/email-pane-confirm-card.spec.ts`.
- `NewMailCardForm.tsx` is the body of the card of a new mail (§18.10). It draws people with `ReplyCardForm`'s `AddressRow`, and `lib/replyCard.ts` holds its rules. Its chips put words in the chat box through `onSuggest`, the one seam (`AgentChat.suggestToComposer`), and send nothing. Fence: `components/newMailCard.test.ts`.
- `lib/redraftCard.ts` holds the rules of a redraft through the chat (§18.11). The form reports each edit, and each steer carries a version of each open new-mail card as `cardDraft`, at most `MAX_CARD_DRAFTS`, the edited ones first. The queue keeps a revised new-mail card as a slot with no buttons, and the card that `revises` it takes its tab. A new-mail card with no link takes a slot only when its To shares an address with the To of the slot's card (`sharesTo`). Any other card shows as its own card. A slot that no card takes ends with ANY end of a run. The hook emits `onRunRested` in its resting branch, and `runRested` moves only the slots. A slot with no new draft reads "The draft did not change." The view leaves a slot for the first live card when the queue changes (`reconcileShown`). A rest that only the settle of `FINISH_MAX_MS` made ends no slot (`restConfirmed`). The composer line shows only while a message goes as a steer. A plain send carries no `cardDraft`, and the nudge says so at rest. ⚠️ The CHAT keeps the edits of each form by key (`formEditsRef` in `AgentChat`, `liveEdits`). A change of tab unmounts the form, and each new message mounts the queue again, so the queue holds no edits. A card that comes back (`reopened`) takes its slot back with those edits. ⚠️ Its form says that the edits are on it only when it started from them (`fromKept`). Else it asks the member to check it. A card with no slot comes back as a new card, unless the member answered it (`reopenable`). The "Changed:" line comes from `diffKeys` of `app/knowledge/lib/wordDiff.ts`, never from the model. ⚠️ The client never changes a tick: the gateway starts the member's unticks unticked (rule 7), and the card draws `ReplyForm.unticked` as its note. Fences: `components/redraftCard.test.ts`, `e2e/email-redraft.spec.ts`.
