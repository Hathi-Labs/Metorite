# STU-CF plan — the code-first Studio

**Epic:** 5541 (STU-CF). **This plan:** task 5542 (STU-CF-0), 2026-12-07.
**Owner decision:** "yes go. make the building experience also better. see how
we were doing it in command center and learn from that" (2026-12-07).
**Owning spec:** `project-docs/specs/ai_studio.md`. This plan sets the order of
the slices. The spec keeps the scope. Metorite keeps the status of each slice.

All paths are relative to the repository root, read on `origin/main` at
`29c14f2ef6`. Abbreviations:

| Short | Path |
|---|---|
| `CP` | `workbench/control_plane/src` |
| `APPS` | `CP/app/build/apps` (the Command Center Workshop) |
| `GW` | `apps/services/gateway/gateway` |
| `ORCH` | `apps/services/orchestrator/orchestrator` |
| `ST` | `packages/acb_skills/acb_skills/studio_tools.py` |

---

## 0. The answer in one page

Today's Studio did not fail because it lacks a code path. **The code path is
built, and every part of it is dark or walled.** Mira had no code tools. The
screen review refuses every version with a screen file. The publisher cannot
approve their own version. So Mira fell back to the manifest model of objects,
fields and views, and built a records form.

Command Center (the Workshop at `/build/apps/<slug>/edit`) was good for four
reasons:

1. The agent wrote real files, which were screens and logic. It did not fill a form.
2. Each turn ended in a live preview, a test run and a checkpoint.
3. The chat showed each code step and each terminal step.
4. Undo was one click.

The code-first Studio takes those four ideas. It takes the parts that are
already on main, and it does not take the Workshop page itself.

The plan has five rungs:

1. Open the walls.
2. Close the loop of build, compile, test and fix in the Studio IDE.
3. Bring the progress view and Undo of Command Center into the Mira dock.
4. Measure Mira against Claude Code.
5. Polish what generated apps show.

§6 redesigns the shape of the IDE: the files on the left, the running app in
the middle, and a build log with Mira on the right.

---

## 1. What made Command Center building good

### 1.1 The build loop

| Part | Where | What it did |
|---|---|---|
| One builder agent per app | `APPS/[slug]/edit/page.tsx:65` (`BUILDER_AGENT = "app-builder"`) | One chat session `app:{slug}`, bound to the workspace of the app |
| Real files | `apps/agents/agent-app-builder/instructions.md:14, 251-314` | `index.html` (T1) or `src/*.tsx` bundled to `dist/bundle.html` (T2), plus `app.json` and `tests.json` |
| The harness | `ORCH/code_session.py:366` (`coding_harness_agent`), `:573` (`build_app_builder_agent`), `:541` (`app_builder_engine_for_run`) | File tools plus `run_command` in a Linux sandbox with no network. This is the one harness that `code_task` also uses |
| Preview after each turn | `APPS/[slug]/edit/page.tsx:1081-1110, 1236-1266` | After a 1.5 s debounce, the page did five things: it refreshed the preview, read the files, synced the draft, made a checkpoint and ran the tests |
| Tests | `APPS/lib/testRunner.ts:385` (`runScenario`), `:584` (`runAllScenarios`) | A hidden frame for each scenario. Each `cc.*` call went to an in-memory store, and the real backend saw no call |
| Error repair | `instructions.md:307-315`, `page.tsx:1330-1374` | The agent ran the build and read its output. A preview error or a failing test filled the composer with "Please fix them" |

### 1.2 The building experience

| Part | Where | What it did |
|---|---|---|
| Step rows in the chat | `CP/components/ThinkingContainer.tsx:657` (`ToolStepRow`) | Each step is one line: a sentence, a target chip, a status and a duration |
| The terminal box | `ThinkingContainer.tsx:435` (`RunDetail`) | A `$` prompt, the command, a live "running" line and the capped output |
| Step sentences | `CP/lib/toolSteps.ts:417` (`isRunStep`), `:606` (`describeToolStep`) | Maps each tool name to a sentence and a kind |
| Checkpoints | `GW/routes/apps/durability.py:535` (`/sync`), `:552` (`/checkpoints`), `:565` (`/restore`) | A git commit on each sync. A restore adds a commit and never rewrites |
| The checkpoint UI | `APPS/[slug]/edit/page.tsx:98-175, 1300-1326` | A list with a confirm step, as a popover on desktop and a sheet on the phone |
| Phone and desktop preview | `page.tsx:773-776, 1788-1833` | A toggle and a 390 × 780 phone frame |

### 1.3 What is reusable on main

| Reuse as it is | Where |
|---|---|
| The browser compile of a TSX screen | `CP/lib/studio/screenCompile.ts` (L1a). esbuild-wasm runs in a Web Worker and never on a server. The limit is 256 KiB in 100 files, and imports come only from `@cc/ui/blocks` and React |
| The screen frame and its SDK | `CP/components/studio/CustomScreen.tsx`, `APPS/lib/ccBridge.ts:516` (`buildScreenSdk`). The screen SDK keeps its nonce in a closure |
| The draft screen preview | `CP/app/studio/screen-preview/page.tsx`, `CP/components/studio/CodeScreenCell.tsx` |
| The repair loop of Mira | `ST:11250` (`studio_check_screen`), `MAX_CHECK_ROUNDS = 3`, over `GW/routes/studio/packages.py:1751, 1788` (`/files/check`). The browser of the author compiles, and it PUTs the result for Mira to read (G16c) |
| The code tools | `ST:11300` (`studio_files`, `studio_file_save`, `studio_check_screen`) |
| Revisions and Undo | `CP/components/studio/RevisionsPanel.tsx` (ONE-3, behind `STUDIO_FOLDER_ORGS`), and the change bar with one-step Undo in `CP/app/studio/build/page.tsx` |
| Step rows | `ToolStepRow`, `RunDetail`, `describeToolStep`, `isRunStep` |
| The test runner idea | `testRunner.ts`. Port the runner, and drop its `cc.storage` data model |

| Do not copy | Why |
|---|---|
| The Workshop page as a whole | One component of 2452 lines. Take the ideas and the hooks |
| `CC_SDK` of the App Runtime | Its script stays in the DOM, so app code can read the nonce (`ccBridge.ts:569-571`). Use the screen SDK |
| The T1/T2 split and the host node build | Two modes, and a host build that needed heavy hardening. Screens compile in the browser in one mode |
| Host git checkpoints (`durability.py`) | A second history store beside Studio revisions. A failed checkpoint is swallowed, so Undo can be missing with no warning |
| "Fix with AI" as a button | The loop needs a person. Mira must read the errors herself (G16c does this already) |
| A refresh that counts messages | `page.tsx:1236-1250`. Racy. The Studio IDE reads the draft when the run ends, and that is better |
| The 474-line builder prompt | Too long. Keep the build skill short |

---

## 2. Why today's Studio built a records form

The owner asked for "a simple calculator that takes an STL file, measures its
volume and gives a cost estimate". Each wall below is a fact on main.

| # | Wall | Where | Effect |
|---|---|---|---|
| W1 | No code tools | `ORCH/_tool_injection.py:4735` (`_drop_studio_code_unless_writable`), `GW/studio/code_right.py:312` (`code_refusal`). The writers list defaults to empty (`code_right.py:131`) | Mira had only the manifest tools of the `studio` and `studio-more` packs (`tool_packs.py:2333, 2352`) |
| W2 | Screen versions cannot be approved | `GW/studio/packages_store.py:2765` (`SCREEN_REVIEW_WAITS`), `:2849-2858` (`_review_waits`) | Any TS or TSX file waits, unless both `STUDIO_CODE_APPROVAL_ORGS` and `STUDIO_CODE_SCREENS_ORGS` hold the org (`flag_registry.py:2034, 2047`). Both are empty |
| W3 | No self-approval | `packages_store.py:2757` (`SELF_APPROVAL`), raised at `:2961` and `:3035` | A solo builder can never install |
| W4 | The client flags are off | `NEXT_PUBLIC_STUDIO_CODE_SCREENS` (`CodeScreenCell.tsx:34-37`), `NEXT_PUBLIC_STUDIO_FILES`, `NEXT_PUBLIC_STUDIO_ONE_IDE` (`CP/app/studio/build/page.tsx:112, 117`) | No Files tab, no screen preview, and no one IDE |
| W5 | No server logic | CE-4b only lists module actions (`STUDIO_MODULE_ACTIONS_ORGS`, `flag_registry.py:2126`). CE-4d waits on the owner | An STL must be read in the browser, in a screen |
| W6 | Bad copy | `CP/lib/studio/blockState.ts:150-156` (`pluralOf` adds "es" to "estimates"). `CP/lib/studio/installConsent.ts:164-178, 211-221` prints raw keys ("Action sets: 5") and "Runs as: No member is named". `ST:~7274-7283` is its Python twin | The app looks unfinished |

So the calculator needed W1, W2, W3 and W4 open at once. No setting opens all
four today. W5 does not block it: the volume of a closed mesh is a sum of
signed tetrahedra, and a screen can compute it in the browser.

---

## 3. The rungs and their slices

The slice ids are `STU-CF-<rung><letter>`. "Exists" names a task that is
already filed. A flag in the Flags column ships default off, unless the row says
otherwise.

### Rung 1 — Open the walls

**Demo:** the owner builds and installs a one-screen coded app alone, in the
HathiLabs org.

| Slice | Title | Scope | Tier | Reuse | Flags |
|---|---|---|---|---|---|
| CF-1a (exists, task 5543) | A builder installs their own coded app in their own org | Allow publisher = approver when the install stays inside the publisher's own org. Keep `SELF_APPROVAL` for sharing beyond the org. Finish L1b, so that a screen-only version opens under the flags | HIGH | `approve_version`, `_review_waits`, `only_code_files` | `STUDIO_CODE_APPROVAL_ORGS`, `STUDIO_CODE_SCREENS_ORGS` |
| CF-1b (exists, task 5540) | Code access made easy | A people picker for "Who can write code", Mira names the setting with a link, and org admins as the proposed default | STANDARD | `code_settings.py:231`, `code_right.py` | none new |
| CF-1c | Mira writes a screen when the ask needs logic | The Studio build skill tells Mira to choose a TSX screen on the UI kit when an app needs input handling, a computation or a custom layout. Add one worked example: a calculator screen. Keep the skill short | STANDARD | `ST` build skill, `studio_file_save` | none (rides W1) |
| CF-1d | The client flags of the code path for one org | Read the client gates (`NEXT_PUBLIC_STUDIO_CODE_SCREENS`, `_FILES`, `_ONE_IDE`, `_IDE_APP`) from the org flag read (`routes/studio/flags.py`), and not from the build. Then one org can open them with no rebuild | STANDARD | `GW/routes/studio/flags.py:381` (`code_screens_allowed`) | `STUDIO_CODE_SCREENS_ORGS` |
| CF-1e | Rung 1 demo | Open the flags for HathiLabs (owner flip). Then the owner builds and installs a one-screen app | owner | — | owner flip |

### Rung 2 — Mira builds like Claude Code

**Demo:** the STL calculator works. Upload an STL, see its volume and its cost,
and save an estimate.

| Slice | Title | Scope | Tier | Reuse | Flags |
|---|---|---|---|---|---|
| CF-2a (BUILT on branch stu-local, task 5548) | The middle pane compiles each save during a run | While Mira works, the App tab compiles each saved screen and PUTs the result to `/files/check` with no click. Then `studio_check_screen` has a fresh answer in each round | STANDARD | `screenCompile.ts`, `CodeScreenCell.tsx`, `packages.py:1751` | `NEXT_PUBLIC_STUDIO_ONE_IDE` (through CF-1d) |
| CF-2b (BUILT on branch stu-local, task 5548) | Runtime errors reach Mira | The screen frame sends `onerror`, unhandled rejections and `console.error` to the same check result. A screen that compiles but throws is not `ok` | STANDARD | the console mirror of `ccBridge.ts`, `frameWatch.ts` | as CF-2a |
| CF-2c | Screen tests | Mira writes `tests/<Name>.json` scenarios. The App tab runs each one in a hidden frame against a fake door seeded by the scenario, and reports the result through `/files/check`. Port `testRunner.ts`, and replace `cc.storage` with `cc.door` | STANDARD | `testRunner.ts:385, 584` | as CF-2a |
| CF-2d | The UI kit has a file input and a result panel | `@cc/ui/blocks` gains a file picker that hands the bytes to the screen (no upload to a server), and a stat or result block. Check that the picker works in the sandboxed frame (`allow-scripts` only) | STANDARD | `@cc/ui/blocks` (L4) | none |
| CF-2e | Save from a screen | A screen saves an estimate to an object through `cc.door.run`, with `ScreenAskCard` for the write | STANDARD | `ScreenAskCard.tsx`, the door | none new |
| CF-2f | Rung 2 demo: the STL calculator | Mira builds it in one session: parse binary and ASCII STL, compute the volume as a sum of signed tetrahedra, multiply by a rate, and save the estimate | owner | — | — |

### Rung 3 — The building experience of Command Center

**Demo:** the owner watches a build step by step, and undoes one step.

| Slice | Title | Scope | Tier | Reuse | Flags |
|---|---|---|---|---|---|
| CF-3a | Studio steps read like code steps | `describeToolStep` gains the Studio code tools. `studio_file_save` shows the path and a diff. `studio_check_screen` shows as a terminal box with the error lines | STANDARD | `toolSteps.ts:606`, `ThinkingContainer.tsx:435, 657` | none |
| CF-3b | A checkpoint for each Mira turn, and Undo of one step | Each run that saves files ends in one labelled revision. The revision list shows the label of the turn and a diff, and Undo restores the revision before it. Use the ONE-3 revisions, not a second git store | STANDARD | `RevisionsPanel.tsx`, the change bar of `studio/build/page.tsx` | `STUDIO_FOLDER_ORGS` |
| CF-3c | Phone and desktop preview | A toggle in the App tab, with a 390 × 780 phone frame | LOW | `APPS/[slug]/edit/page.tsx:1788-1833` (pattern only) | as CF-2a |
| CF-3d | The repair shows in the chat | A step "Fixing 2 errors, round 1 of 3", and a plain stop sentence when the rounds run out | LOW | `MAX_CHECK_ROUNDS` | none |
| CF-3e | Rung 3 demo | The owner watches a build and undoes one step | owner | — | — |

### Rung 4 — The quality bar

**Demo:** Mira matches Claude Code on five small apps.

| Slice | Title | Scope | Tier | Reuse | Flags |
|---|---|---|---|---|---|
| CF-4a | The benchmark set | Five app briefs with the STL calculator first, a short score rubric, and a capture script on the visual-review rig | LOW | `e2e/visual/harness.ts` | none |
| CF-4b | Claude Code builds the five | Build each app through the outside kit (ONE-5, ONE-6) and capture it | LOW | `studio_pull`, `studio_check`, `studio_push` | `STUDIO_FOLDER_ORGS` |
| CF-4c | Mira builds the five and the gaps get tasks | Capture side by side, score, and file one task for each gap | LOW | — | — |

### Rung 5 — Polish generated apps

| Slice | Title | Scope | Tier | Reuse | Flags |
|---|---|---|---|---|---|
| CF-5a | Right plurals | `pluralOf` keeps a label that is already plural. Prefer the plural label of the object when the manifest has one. Add test cases for "Estimates", "Status" and "Category" | LOW | `blockState.ts:150` | none |
| CF-5b | The install card says what the app does | Replace raw key counts ("Action sets: 5") with sentences. Say "Runs as the member who uses it" when no member is named. Change the TS and Python twins together | LOW | `installConsent.ts`, `ST:~7274-7283` | none |
| CF-5c | Empty states and casing | "No saved estimates yet", not "No Saved estimates yet" | LOW | `blockState.ts:97, 101`, `GenerativeUINode.tsx:180` | none |
| CF-5d | The layout fits the app | An app with one screen and no list shows no left rail and no "All …" view | STANDARD | `AppFrame.tsx`, `StudioAppFrame.tsx` | none |

### Rung R3 — Apps reach company data as the viewer (task 5549)

**Demo 1, "Sales pulse":** a screen shows the viewer's own CRM deals with
stat tiles, a chart and a table. **Demo 2, "Approvals":** a screen updates
20 rows in one batch, and no card opens.

The owner approved the shape on task 5545 (Q1: the click is the consent. Q2:
company data as the viewer). `ai_studio.md` §14 Group R3 holds the scope, the
acceptance and the verify commands of each slice. The slices ship dark behind
`STUDIO_SCREEN_SDK_ORGS`.

| Slice | Title | Scope | Tier | Demo | Needs | Flags |
|---|---|---|---|---|---|---|
| R3-A1 | The screen reads its own data in pages | `cc.me()`, and `cc.data(o).list` with `{rows, total, atLeast, next}` and an opaque cursor, and `cc.data(o).get`. The bridge and the kit, plus one read of the viewer | STANDARD | part of both | DOC-1 | `STUDIO_SCREEN_SDK_ORGS` |
| R3-B1 | `cc.records` reads as the viewer | Deals, companies, contacts and tasks with list and get, and calendar with list only. The screen allowlist is the `sandbox` rows, through the loopback of the door op | HIGH | Sales pulse | A1 | `STUDIO_SCREEN_SDK_ORGS` |
| R3-A2 | The click is the consent | `create`, `update`, `remove` and `batch` on the app's own objects, with no card, after a click of the viewer. A batch holds at most 50 ops, all or none | HIGH | Approvals | A1 | `STUDIO_SCREEN_SDK_ORGS` |
| R3-B2 | `cc.records` writes as the viewer | A CRM update, and a task create and update, through the `sandbox_write` rows | HIGH | edit a deal from a screen | B1, A2 | `STUDIO_SCREEN_SDK_ORGS` |
| R3-C | `cc.ai.complete` | A metered model call on the org's credits, with a cap for each viewer | HIGH, money | an AI summary tile | A1 | `STUDIO_SCREEN_AI_ORGS` and `STUDIO_SCREEN_SDK_ORGS` (owner only on production) |
| R3-D | `cc.files` | Attach a PDF or an image to a `file` field of the app's own record | HIGH | attach a PDF | A2, the note of FO-10 | `STUDIO_SCREEN_SDK_ORGS` |
| R3-E | The calendar rows | A calendar create waits on the class decision of MCP-P4 (WS-MCP) | owner of WS-MCP | none | MCP-P4 | none |

Take A1 and B1 first, because they only read. A2 holds the change of the
consent rule, so it comes second. The chat-tool actions stay with task 5550
(R4). A later CF-3 slice takes select-to-edit in the preview.

**Status, 2026-12-08:** R3-A1, R3-B1, R3-A2 and R3-B2 are BUILT on `stu-local-sdk`,
dark behind `STUDIO_SCREEN_SDK_ORGS`. R3-C is BUILT on `stu-local-sdk`, dark behind
`STUDIO_SCREEN_AI_ORGS` and `STUDIO_SCREEN_SDK_ORGS`. Only the owner flips
`STUDIO_SCREEN_AI_ORGS` on production, because each call spends credits. D and
E are open.

### Follow-up docs slice

**CF-0b (docs, LOW).** Write the STU-CF rows into `ai_studio.md` §14, and the
decision line into `work_plan.md` §3. The decision line says that Mira writes
code by default when an app needs custom screens or logic, and that it amends
the "prebuilt first" order of the north star of 2026-12-01. The D-number is
taken at merge.

---

## 4. The exact code points for rung 1

| Wall | File:line | Change |
|---|---|---|
| W3 self-approval | `GW/studio/packages_store.py:2757` (`SELF_APPROVAL`), `:2961-2962` (in `approve_version`), `:3035-3036` (account approve) | CF-1a: allow publisher = approver when the target is the publisher's own org only. Keep the refusal for a wider share |
| W2 screen review | `packages_store.py:2765` (`SCREEN_REVIEW_WAITS`), `:2849-2858` (`_review_waits`), `:2862-2874` (`_check_code_approve`), `:2881` (`request_org_approval`, the refusal at `:2915`), and `GW/routes/studio/packages.py:2490-2496, 3281` | CF-1a: finish L1b so a screen-only version opens under the two flags. Read `holds_screen_files` and `only_code_files` first |
| W2 flags | `packages/acb_common/acb_common/flag_registry.py:2034` (`studio_code_approval_orgs`), `:2047` (`studio_code_screens_orgs`), with the readers in `GW/routes/studio/flags.py:381` | CF-1e: the owner flip for HathiLabs |
| W1 code right | `GW/studio/code_right.py:312-350` (`code_refusal`), `:131` (the empty default), and `GW/routes/studio/code_settings.py:231` (PUT) | CF-1b (task 5540) |
| W1 tool filter | `ORCH/_tool_injection.py:4679-4686` (the filter chain), `:4693-4732` (`_code_right_writable`), `:4735-4753` (`_drop_studio_code_unless_writable`), and `ST:10687` (`code_right_writable`) | No change. It opens when the writers list holds the member |
| W1 code tools | `ST:11300-11302` (`STUDIO_CODE_TOOLS`, `STUDIO_CODE_NAMES`) and the pack `studio-code` | CF-1c: the build skill names when to use them |
| W4 client gates | `CP/app/studio/build/page.tsx:112, 117`, `CP/components/studio/CodeScreenCell.tsx:34-37` and `CP/app/studio/build/components/PreviewTab.tsx:32` | CF-1d: read each gate from the org flag read |

---

## 5. Risks, and the seams not to duplicate

### 5.1 Risks

- **Self-approval is a control.** CF-1a weakens a review for one case. Keep it
  to the publisher's own org. Log the install as self-approved. The tier is HIGH.
- **Screen code runs in the member's browser.** The frame has `allow-scripts`
  only and an opaque origin. The screen SDK keeps the nonce in a closure. Do
  not widen the sandbox for the file picker of CF-2d. If the picker does not
  work in that frame, the parent page must pick the file and post the bytes in.
- **The compile happens in the author's browser.** With no page open, Mira's
  check has nothing fresh to read. CF-2a must say so in the tool answer
  ("Open the app to check it"), and must never answer `ok`.
- **A NEXT_PUBLIC flag is a build-time switch.** It cannot open for one org.
  CF-1d moves each gate to the org flag read before any demo.
- **The sandbox is not live.** `agent_sandbox.md` says that no session reaches
  the sandbox box yet. So rung 2 keeps all logic in the browser. Server modules
  (CE-4d) stay out of this epic.
- **Prompt size.** A long build skill crowds out the app. Keep the skill short,
  with one worked example.

### 5.2 Seams not to duplicate

| Seam | The one owner | Do not add |
|---|---|---|
| The screen compile | `CP/lib/studio/screenCompile.ts` | A server compile or a second bundler |
| The data door | `cc.door` and the action catalog | `cc.storage` or `app_data` of the Custom Apps |
| History and Undo | ONE-3 revisions and the change bar | Host git checkpoints |
| The repair loop | `studio_check_screen` and `/files/check` | A second error channel |
| The coding harness | `coding_harness_agent` (`ORCH/code_session.py:366`) | A second agent loop (D139) |
| The progress UI | `ToolStepRow`, `RunDetail`, `describeToolStep` | A Studio-only progress view |
| The assistant | the shell dock (D87 to D89) | A chat inside the Studio page |
| The app frame | `StudioAppFrame.tsx` (D219) | A second frame for coded apps |

---

## 6. The IDE redesign

**Owner, 2026-12-07 (comment on task 5542):** "I hoep the studio IDE shape is
now planned to be resesigned?" Yes. This section is that redesign. It feeds
rungs 2 and 3.

### 6.1 Today's IDE, and its faults

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ▣ A simple calculater that takes            [Publish] [Outside kit]          │  ← F3
├──────────────────┬───────────────────────────────────────────┬───────────────┤
│ ▾ App            │  Preview │ Data │ Views │ Pages │ Code     │ Mira (dock)   │
│   ▸ Data         │ ┌───────────────────────────────────────┐ │               │
│      None yet    │ │                                       │ │               │
│   ▸ Views        │ │   This draft has no object yet.       │ │  ← F4         │  ← F2
│      None yet    │ │                                       │ │               │
│   ▸ Pages        │ └───────────────────────────────────────┘ │               │
│      None yet    │                                           │               │
│   ▸ Rail  ...    │                                           │               │
│   ▸ Actions ...  │                                           │               │
│   ▸ Rules ...    │  ← F1                                     │               │
│   ▸ Workflows    │                                           │               │
│   ▸ Skill        │                                           │               │
│   ▸ Code blocks  │                                           │               │
└──────────────────┴───────────────────────────────────────────┴───────────────┘
```

| Fault | What the member sees | Where |
|---|---|---|
| F1 | The left pane lists the manifest model: Data, Views, Pages, Rail, Actions, Rules, Workflows, Skill and Code blocks, each "None yet". It does not list the files of the app | `CP/lib/studio/buildOutline.ts:1-8` ("the app, then seven branches"), `:61` (`NONE_YET`), `:73` |
| F2 | The middle says "This draft has no object yet." A coded app with screens and no object looks empty | `CP/app/studio/build/components/PreviewTab.tsx:92`, `DataTab.tsx:107` |
| F3 | The header shows the raw prompt as the app name | `CP/app/studio/build/page.tsx:131` (`AppTopBar title`). The draft name holds the raw request (the owner's capture) |
| F4 | The dock shows a chat, and no build log. A save of a file is one line with no diff, and a check shows no output | `CP/lib/toolSteps.ts:606` has no sentence for the Studio code tools |
| F5 | There is no Run, Test or History in the header. Undo is a one-step change bar | `CP/app/studio/build/page.tsx:343-352` (Publish and the outside kit only) |
| F6 | A new app opens on an empty manifest page. It does not open on a question or a plan | the owner's capture of `/studio/build` |

### 6.2 The new shape

```
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ 🧮 STL cost calculator  · Draft      [▶ Run] [✓ Test 3/3] [⟲ History] [Install ▾]     │
├───────────────────┬──────────────────────────────────────────┬───────────────────────┤
│ FILES          ⌃  │  ● App   │ Calculator.tsx │ volume.ts ×  │ Mira                  │
│ ▾ screens         │ ┌──────────────────────────────────────┐ │ ┌───────────────────┐ │
│   Calculator.tsx  │ │  STL cost calculator      [▭] [▯]    │ │ │ Plan              │ │
│   History.tsx     │ │                                      │ │ │ 1 Upload screen ✓ │ │
│ ▾ logic           │ │  ┌ Drop an STL file ─────────────┐   │ │ │ 2 Volume logic  ✓ │ │
│   volume.ts       │ │  │        part.stl  (1.2 MB)      │   │ │ │ 3 Cost + save   … │ │
│   cost.ts         │ │  └────────────────────────────────┘   │ │ └───────────────────┘ │
│ ▾ data            │ │  Volume      48.3 cm³                 │ │ ✎ wrote logic/volume.ts│
│   Estimate        │ │  Rate        ₹12 / cm³                │ │   +42 −0      [diff ▸] │
│ ▾ tests           │ │  Cost        ₹580                     │ │ $ check screens        │
│   calculator.json │ │              [Save estimate]          │ │ │ Calculator.tsx:31    │
│                   │ └──────────────────────────────────────┘ │ │ │ 'mesh' is undefined  │
│ ▸ Settings        │  Console (0)   Problems (0)               │ │ ✎ fixed Calculator.tsx │
│                   │                                           │ $ test  3 passed       │
│                   │                                           │ [ Ask Mira…         ⏎ ]│
└───────────────────┴──────────────────────────────────────────┴───────────────────────┘
```

| Part | What it does | Reuse |
|---|---|---|
| **Top** | A clean name and an icon. Mira names the app from the plan and never from the raw prompt. Run reloads the preview. Test runs the scenarios and shows "3/3". History opens the checkpoints. Install opens the install card. The top shows no manifest word | `AppTopBar`. The Workshop header pattern (`APPS/[slug]/edit/page.tsx:1669-1720`, the checkpoint popover) |
| **Left** | The real files of the app: screens, logic, data and tests. They show as a code tree that folds away. "Data" lists each object once, as a file-like node. The manifest model moves under one folded "Settings" node | `CP/lib/code/fileTree.ts` (`buildFileTree`), the Workshop tree render (`APPS/[slug]/edit/page.tsx:203-219`), and `buildOutline` with its Files branch (G8c) |
| **Middle** | The running app is the first tab. A desktop and phone toggle sits in its corner. Each open file is a tab in Monaco. A Console and a Problems line sit below. An app with screens and no object is not "empty" | `CodeScreenCell.tsx`, `CustomScreen.tsx`, `CP/components/CodeEditor`, `FilesTab.tsx`, and the Workshop device toggle (`page.tsx:1788-1833`) |
| **Right** | Mira in the shell dock, with a build log: the plan card, each file written (with a diff), each check and test run as a mini terminal, each error and each fix | `ToolStepRow`, `RunDetail`, `describeToolStep`, and the G2 plan card |
| **History** | A list of checkpoints, one for each Mira turn and each save, with a label and a diff. Undo restores one step | `RevisionsPanel.tsx` (ONE-3), and the Workshop `CheckpointsPanel` pattern (`page.tsx:98-175`) |

### 6.3 The phone

```
┌──────────────────────────┐      ┌──────────────────────────┐
│ 🧮 STL cost calculator ⋯ │      │ 🧮 STL cost calculator ⋯ │
├──────────────────────────┤      ├──────────────────────────┤
│  Drop an STL file        │      │ Mira                     │
│  part.stl (1.2 MB)       │      │ ✎ wrote logic/volume.ts  │
│  Volume   48.3 cm³       │      │ $ test  3 passed         │
│  Cost     ₹580           │      │                          │
│  [Save estimate]         │      │ [ Ask Mira…           ⏎ ]│
├──────────────────────────┤      ├──────────────────────────┤
│  App   Files   Mira      │      │  App   Files   Mira      │
└──────────────────────────┘      └──────────────────────────┘
```

The phone has three tabs: App, Files and Mira. The App tab opens first. The
History and Install commands go in the `⋯` menu. This keeps the bottom tabs of
`CP/app/studio/build/page.tsx:118-122` and adds no second chat.

### 6.4 The first screen of a new app

```
┌──────────────────────────────────────────────────────────────────────┐
│ ✦ New app                                                            │
├──────────────────────────────────────────────────────────────────────┤
│  You: a simple calculator that takes an STL file, measures its        │
│       volume and gives a cost estimate                                │
│                                                                      │
│  Mira: Two questions first.                                          │
│   1. Which unit is the file in?      (mm) (cm) (inch)                 │
│   2. How do you price it?            (rate per cm³) (rate + setup fee)│
│                                                                      │
│  ┌ Plan: STL cost calculator ─────────────────────────────────────┐   │
│  │ Screens  Calculator (upload, volume, cost), History            │   │
│  │ Logic    volume.ts (signed tetrahedra), cost.ts                 │   │
│  │ Data     Estimate (file name, volume, cost, date)               │   │
│  │ Tests    3 scenarios                                            │   │
│  │                                 [Change the plan]  [Build it ▶] │   │
│  └─────────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────┘
```

A new app never opens on an empty manifest page. Mira asks at most two
questions. Then she shows the plan card, and "Build it" opens the IDE of §6.2
with the build log running. The G2 interview and plan card already exist, and
they are dark. This slice turns them into the start of the code-first build.

### 6.5 The slices of the redesign

These slices sit in rungs 2 and 3. Each one ships behind
`NEXT_PUBLIC_STUDIO_ONE_IDE`, which CF-1d moves to the org flag read.

**Built on 2026-12-07 (task 5548, branch `stu-local-ide`):** CF-6a, CF-6b, CF-6d,
CF-6g and CF-6h, and the name rule of CF-6c. The Test count of CF-6d is a pill
that says "No tests yet". CF-6e and CF-6f are not built. `ai_studio.md` §6.3
holds the shape.

| Slice | Rung | Title | Scope | Tier | Reuse |
|---|---|---|---|---|---|
| CF-6a | 2 | The left pane lists the files | A Files tree first: screens, logic, data and tests. Fold the manifest branches into one "Settings" node. Drop each "None yet" from the default view | STANDARD | `buildFileTree`, `buildOutline` |
| CF-6b | 2 | The middle runs the app | The App tab draws the compiled screens with a desktop and phone toggle, and adds a Console and a Problems line. An app with screens and no object is not empty. Open files become tabs | STANDARD | `CodeScreenCell`, `CustomScreen`, `FilesTab`, `CodeEditor` |
| CF-6c | 2 | A clean name and icon | Mira names the app from the plan. The top bar shows the name, an icon and Draft, and never the raw prompt | LOW | `AppTopBar`, `studio_save` |
| CF-6d | 3 | The top commands | Run, Test (with a pass count), History and Install. Remove manifest words from the top | STANDARD | `RevisionsPanel`, CF-2c, the install card |
| CF-6e | 3 | The build log in the dock | The plan card, each file written with a diff, each check and test as a terminal box, each error and fix. This is CF-3a, given its place in the dock | STANDARD | `ToolStepRow`, `RunDetail`, `describeToolStep` |
| CF-6f | 2 | The first screen | At most two questions, the plan card, then Build it. No empty manifest page | STANDARD | G2 interview and plan card |
| CF-6g | 3 | The phone | Three tabs: App, Files and Mira. The commands go in `⋯` | LOW | `page.tsx:118-122` |
| CF-6h | 3 | Capture before and after | Run the visual-review rig on the old and the new IDE in light mode, at compact density, under a changed accent and at 390 px | LOW | `e2e/visual/harness.ts` |

### 6.6 What the redesign must not do

- It must not mount a chat in the page. Mira stays in the shell dock (D87 to D89).
- It must not add a second file store. The files are the draft files of the package.
- It must not add a second palette. Each new control comes from the design system (`workbench/control_plane/DESIGN_SYSTEM.md`).
- It must not remove the manifest model. A manifest app still opens, and its branches sit under "Settings".
