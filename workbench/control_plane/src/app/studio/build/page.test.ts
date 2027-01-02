/**
 * STU-G3a fence: the Studio IDE route is gated, is no pane, and mounts no shell part of its own.
 *
 * Mutation 1: give `/studio/build` a nav entry in `nav.ts`. "is in no nav pane" turns red.
 * Mutation 2: move the route out of `/studio` or map it to no feature. "is gated by the feature of /studio" turns red.
 * Mutation 3: import `AgentChat`, `NotificationBell` or a palette into the page or its parts. "mounts no shell part" turns red.
 * Mutation 4: add a key handler to the page or its parts. "mounts no shell part" turns red.
 * Mutation 5: drop `useAssistantFacts` or `ideFacts` from the page. "publishes the package facts" turns red.
 * Mutation 6: make the page write: add `fetch(`, `PUT` or `POST` to it. "writes only through the one save" turns red.
 *
 * STU-G3c (direct edits) changed two fences and added the rest:
 * Mutation 7: import Monaco in the Code tab or in the Workshop page, not through `CodeEditor`. "has one editor wrapper" turns red.
 * Mutation 8: give the Code tab a `readOnly` option again. "draws an editable editor" turns red.
 * Mutation 9: give the facts the working copy, `editor.shown`, in place of the stored `draft.manifest`. "gives Mira the stored draft" turns red.
 * Mutation 10: drop `useLeaveGuard` from the hook. "asks before a member leaves" turns red.
 * Mutation 11: drop `UnsavedMark` from the bar or the Workshop page. "shares the unsaved mark" turns red.
 * Mutation 12: put a `PUT` in a tab or in the page. "writes only through the one save" turns red.
 * ONE-1a: put Data, Views, Pages or Code into the ONE_IDE branch, or drop TABS from the flag-off branch.
 *   "flag off keeps TABS" or "flag on has no Data, Views, Pages or Code tab" turns red.
 * ONE-1a: put a key handler in the page beside `useIdeFoldKey`. "mounts no shell part" turns red.
 * ONE-1a fix round: draw a second ProblemsPanel, drop `followSelected`, drop the Files branch pick, or
 *   pass `languageOf` with the flag off. The ONE-1a fences below turn red.
 * Fix round 1: add `addCommand(` to `CodeEditor`, drop `key={editorKey}`, use a bare `Input` for a label, or call `onRevert` with no question. The fences of P1-b to P2-a turn red.
 * STU-I11b: import `createRealDoor`, `createDoorKeeper` or `getPackage` into a part, call `createLivePreviewDoor(`
 *   twice, or drop `?preview=1` from it. Or mount `LiveApp` with no check of the view. "the app pane reaches the network only through createLivePreviewDoor" turns red.
 */
import { readFileSync, readdirSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";

const here = new URL("./", import.meta.url);
const read = (rel: string) => readFileSync(new URL(rel, here), "utf8").replace(/\r\n/g, "\n");
const page = read("page.tsx");
const parts = readdirSync(new URL("./components/", here)).map((f) => read(`components/${f}`));
const all = [page, ...parts].join("\n");

describe("/studio/build", () => {
  it("is gated by the feature of /studio", () => {
    const studio = featureForPath("/studio");
    expect(studio).toBeTruthy();
    expect(featureForPath("/studio/build")).toBe(studio);
  });

  it("is in no nav pane", () => {
    expect(PANES.some((p) => p.href.startsWith("/studio/build"))).toBe(false);
  });

  it("mounts no shell part of its own", () => {
    // `CommitInput` handles Escape on its own text field. That is a local control, not a shell key handler.
    const shellScan = [page, ...parts.filter((p) => !p.includes("export default function CommitInput"))].join("\n");
    expect(shellScan).not.toMatch(/NotificationBell|AgentChat|AssistantRail|SearchPalette|CommandPalette|keydown|onKeyDown|isOpenShortcut/);
    expect(all).not.toMatch(/addEventListener\(\s*["']key/);
    // ONE-1a: the one key handler of the page is `useIdeFoldKey`, allowed by its name. A second fails.
    expect(page.match(/\buse\w*Key\(/g)).toEqual(["useIdeFoldKey("]);
    expect(page).not.toMatch(/addEventListener|keyup|onKeyUp/);
  });

  it("publishes the package facts, and opens the dock through the shell", () => {
    expect(page).toContain("useAssistantFacts(");
    expect(page).toContain("ideFacts(");
    expect(page).toContain("openAssistant()");
  });

  it("uses the app bar with a way back to Studio", () => {
    expect(page).toContain("<AppTopBar");
    expect(page).toContain('href: "/studio"');
  });

  it("shows the off state as an empty state, not an error", () => {
    expect(page).toContain("AI Studio may be off for your workspace, or the app is not yours.");
    expect(page).toContain("Go back to Studio");
    expect(page).toContain("watch.off");
  });

  it("writes only through the one save", () => {
    // No tab and no page calls the network. The one PUT is in `draftSave.ts`, to the draft route of the package.
    expect(all).not.toMatch(/\bfetch\(|method:\s*["'](?:POST|PUT|PATCH|DELETE)/);
    const lib = (f: string) => readFileSync(new URL(`../../../lib/studio/${f}`, here), "utf8");
    const save = lib("draftSave.ts");
    expect(save.match(/method:\s*["'](?:POST|PUT|PATCH|DELETE)["']/g)).toEqual(['method: "PUT"']);
    expect(save).toContain("/draft?based_on=");
    // The hook and the state module reach the network through it and nowhere else.
    expect(lib("useDraftEditor.ts")).not.toMatch(/\bfetch\(/);
    expect(lib("draftEditor.ts")).toContain("saveDraft(");
    expect(page).toContain("useDraftEditor(");
  });

  it("the app pane reaches the network only through createLivePreviewDoor", () => {
    // STU-I11b. The one exception to "no tab calls the network": a declared mcp read, with preview=1.
    // STU-RUN-2 (task 6019): the Live view is the one other exception. It draws the published app on its real door.
    const liveApp = read("components/LiveApp.tsx");
    const others = [page, ...parts.filter((x) => x !== liveApp)].join("\n");
    expect(others).not.toMatch(/\b(?:createRealDoor|createDoorKeeper|getPackage|getLivePackage)\b/);
    expect(liveApp).not.toMatch(/\b(?:createRealDoor|getPackage)\b/);
    expect(liveApp.match(/getLivePackage\(/g)).toHaveLength(1);
    // Only the stage mounts it, and only under the Live view.
    expect(parts.filter((x) => x.includes("<LiveApp "))).toHaveLength(1);
    expect(read("components/Stage.tsx")).toMatch(/\{live \? \([\s\S]*?<LiveApp [\s\S]*?\) : null\}/);
    const pane = read("components/AppPreview.tsx");
    expect(pane.match(/createLivePreviewDoor\(/g)).toHaveLength(1);
    const door = readFileSync(new URL("../../../lib/studio/realDoor.ts", here), "utf8").replace(/\r\n/g, "\n");
    const start = door.indexOf("export function createLivePreviewDoor(");
    expect(start).toBeGreaterThan(0);
    const body = door.slice(start, door.indexOf("\n}\n", start));
    expect(body).toContain("?preview=1");
    expect(body).not.toMatch(/\b(?:PUT|PATCH|DELETE)\b/);
  });

  it("leaves Publish out: Mira publishes after the plan card", () => {
    expect(all).not.toMatch(/>\s*Publish\s*</);
  });

  it("has the four tabs and the three phone sections", () => {
    for (const label of ["Preview", "Data", "Views", "Code"]) expect(page).toContain(`label: "${label}"`);
    for (const label of ["Explorer", "Editor", "Problems"]) expect(page).toContain(`label: "${label}"`);
  });

  it("draws an editable editor for the Code tab", () => {
    const code = read("components/CodeTab.tsx");
    // Read only only while a save is in flight (fix round 1, P1-b), never by itself.
    expect(code).toContain("readOnly={readOnly}");
    expect(code).not.toContain("readOnly: true");
    expect(code).toContain("<CodeEditor");
    expect(code).toContain("onChange={onText}");
  });

  it("has one editor wrapper, used by the Studio IDE and by the App Workshop", () => {
    const wrapper = readFileSync(new URL("../../../components/CodeEditor.tsx", here), "utf8");
    expect(wrapper).toContain('import("@monaco-editor/react")');
    expect(wrapper).toContain("useMonacoTheme()");
    const workshop = readFileSync(new URL("../../build/apps/[slug]/edit/page.tsx", here), "utf8");
    for (const user of [read("components/CodeTab.tsx"), workshop]) {
      expect(user).toContain("<CodeEditor");
      expect(user).not.toContain("@monaco-editor/react");
      expect(user).not.toContain("useMonacoTheme");
    }
  });

  it("shares the unsaved mark with the App Workshop", () => {
    const workshop = readFileSync(new URL("../../build/apps/[slug]/edit/page.tsx", here), "utf8");
    expect(workshop).toContain("<UnsavedMark />");
    expect(read("components/EditBar.tsx")).toContain("<UnsavedMark label />");
  });

  it("gives Mira the stored draft and its hash, never the edit that is not saved", () => {
    expect(page).toMatch(/ideFacts\(\{ id: draft\.id, name: draft\.name \}, draft\.manifest, draft\.manifestHash\)/);
    expect(page).not.toMatch(/ideFacts\([^)]*editor\.shown/);
  });

  it("asks before a member leaves with unsaved edits", () => {
    const hook = readFileSync(new URL("../../../lib/studio/useDraftEditor.ts", here), "utf8");
    expect(hook).toContain("useLeaveGuard(dirty");
  });

  it("opens the Problems panel for a refusal of the server check", () => {
    expect(page).toContain("server.length > 0");
    // The browser check also gets the stored targets (REL-R4a, the held rule).
    expect(page).toContain("[...server, ...checkDraft(manifest, stored)]");
  });

  it("hands the held brief to the shell only after the facts, and sends it as an ask", () => {
    expect(page).toContain("sendHeldBrief(");
    expect(page.indexOf("useAssistantFacts(")).toBeLessThan(page.indexOf("sendHeldBrief("));
    expect(page).toContain("openAssistant({ text, fresh: true })");
  });

  it("publishes no facts when the app is gone (404), so Mira never saves to a deleted app", () => {
    expect(page).toMatch(/useAssistantFacts\(\s*draft && !watch\.off/);
  });

  it("folds the app nav while it is open and gives it back on leave", () => {
    expect(page).toContain("useOptionalSidebarFold");
    expect(page).toContain("foldForWork()");
    expect(page).toContain("foldOnOpen(");
    expect(page).toContain("autoFoldEnabled()");
    expect(page).toContain("restoreOnLeave(");
    expect(page).toContain("dockFoldsNav(");
    expect(page).toMatch(/now\.toggle\(\)/);
    // A strict-mode remount must not give the nav back: the give-back waits one tick and the effect cancels it.
    expect(page).toMatch(/leaveTimer\.current = setTimeout/);
    expect(page).toMatch(/clearTimeout\(leaveTimer\.current\)/);
  });

  it("gives the phone Problems panel a toggle that works", () => {
    expect(page).not.toContain("onToggle={() => {}}");
    expect(page).toContain("phoneProblemsOpen");
  });

  it("reveals an Action, a Workflow or the Skill in the Code tab", () => {
    expect(page).toContain("reveal");
    expect(read("components/CodeTab.tsx")).toContain("findLine(");
    expect(read("components/CodeTab.tsx")).toContain("revealLineInCenter");
  });

  it("shows a pending state on the Build it buttons of the library", () => {
    const gallery = readFileSync(new URL("../components/AppsGallery.tsx", here), "utf8");
    expect(gallery).toContain("loading={building}");
  });

  // ── Fix round 1 ──
  it("binds the save key per editor, only when a caller asks, and disposes it (P1-d)", () => {
    const wrapper = readFileSync(new URL("../../../components/CodeEditor.tsx", here), "utf8");
    expect(wrapper).not.toContain("addCommand(");
    expect(wrapper).toContain("if (save.current)");
    expect(wrapper).toContain("ed.onKeyDown(");
    expect(wrapper).toContain("bound.current?.dispose()");
    // The Workshop passes no onSave, so its own document handler still gets Ctrl+S.
    const workshop = readFileSync(new URL("../../build/apps/[slug]/edit/page.tsx", here), "utf8");
    expect(workshop).not.toMatch(/<CodeEditor[^>]*onSave/);
    expect(workshop).toContain('(e.metaKey || e.ctrlKey) && e.key === "s"');
    expect(workshop).toContain("if (fileDirty) saveFile()");
  });

  it("reads the save key by the key code, with Ctrl or Cmd (P1-d)", async () => {
    const { isSaveKey } = await import("../../../components/CodeEditor");
    expect(isSaveKey({ ctrlKey: true, metaKey: false, keyCode: 49 }, 49)).toBe(true);
    expect(isSaveKey({ ctrlKey: false, metaKey: true, keyCode: 49 }, 49)).toBe(true);
    expect(isSaveKey({ ctrlKey: false, metaKey: false, keyCode: 49 }, 49)).toBe(false);
    expect(isSaveKey({ ctrlKey: true, metaKey: false, keyCode: 50 }, 49)).toBe(false);
  });

  it("keeps the label controls local until blur or Enter (P1-e)", () => {
    for (const f of ["DataTab.tsx", "ViewsTab.tsx"]) {
      const src = read("components/" + f);
      expect(src).toContain("<CommitInput");
      expect(src).not.toContain("onChange={(e) => onChange(updateField(manifest, name, key, { label");
      expect(src).not.toContain("onChange={(e) => onChange(updateView(manifest, id, { title");
      expect(src).not.toContain("onChange={(e) => onChange(renameObject(");
    }
    const commit = read("components/CommitInput.tsx");
    expect(commit).toContain("onBlur={commit}");
    expect(commit).toContain("onSubmit=");
  });

  it("locks the tabs and the Code editor while a save is in flight (P1-b)", () => {
    expect(page).toContain("const locked = editor.locked");
    expect(page).toContain("readOnly={editor.state.saving || change.undoing}");
  });

  it("asks before Revert and Reload drop an edit, and offers Copy my JSON (P2-a)", () => {
    const bar = read("components/EditBar.tsx");
    expect(bar).toContain("<ConfirmDialog");
    expect(bar).toContain("Copy my JSON");
    expect(bar).toContain('setAsk("revert")');
    expect(bar).not.toContain("onClick={onRevert}");
    expect(bar).not.toContain("onClick={onReload}");
  });

  it("keys the Code editor by the draft, so Undo cannot bring back older text (P1-c)", () => {
    expect(read("components/CodeTab.tsx")).toContain("key={editorKey}");
    expect(page).toContain("editorKey={editor.codeKey}");
    expect(page).toContain("text={editor.codeText}");
  });

  it("tells the page about typed text that is not committed, and Escape resets it (fix 2)", () => {
    const c = read("components/CommitInput.tsx");
    expect(c).toContain("usePendingText()");
    expect(c).toContain("report(1)");
    expect(c).toContain("report(-1)");
    expect(c).toContain('e.key === "Escape"');
    expect(page).toContain("PendingTextContext.Provider");
    expect(page).toContain("useDraftEditor(pkg, watch, pendingText)");
    const hook = readFileSync(new URL("../../../lib/studio/useDraftEditor.ts", here), "utf8");
    expect(hook).toContain("|| pendingText > 0");
  });

  it("disables Reload while a save runs, and says so when the clipboard is absent (fix 2)", () => {
    const bar = read("components/EditBar.tsx");
    expect(bar).toContain("disabled={saving} onClick={reload}");
    expect(bar).toContain("if (!navigator.clipboard)");
  });

  it("blocks the delete of a field that a rule names (fix 2)", () => {
    expect(read("components/DataTab.tsx")).toContain("rulesNaming(m, object, ask.key)");
  });

  // ── G8c: the Files branch and tab ──
  it("draws the Files branch only from the hook, and the tab only with the branch (G8c)", () => {
    expect(page).toContain("useDraftFiles(pkg, FILES_ON)");
    // Dark: the flag is the build-time public rule, and the hook gets it. Off, no GET and no branch.
    expect(page).toContain('const FILES_ON = process.env.NEXT_PUBLIC_STUDIO_FILES === "1";');
    const hook = read("../../../lib/studio/useDraftFiles.ts");
    expect(hook).toContain("if (enabled) void read(null)");
    expect(hook).toContain("branch: enabled && filesBranchShown(state.loaded)");
    expect(page).toContain("files: files.branch ?");
    expect(page).toContain("files.branch ? [...TABS.slice(0, -1), FILES_TAB");
    expect(page).toContain('tab === "files" && files.branch');
    // The Files tab is no part of the base TABS, so a member with no files and no right never sees it.
    expect(page).not.toMatch(/const TABS = \[[^\]]*files/);
  });
  it("makes the Files tab edit TS in the one editor, with a path, and asks before a loss (G8c)", () => {
    const tab = read("components/FilesTab.tsx");
    expect(tab).toContain("<CodeEditor");
    expect(tab).toContain('language={languageOf?.(selected) ?? "typescript"}');
    expect(tab).toContain("path={selected}");
    expect(tab).toContain("readOnly={locked}");
    expect(tab).toContain("<ConfirmDialog");
    expect(tab).toContain('setAsk("delete")');
    expect(tab).toContain('setAsk("clear")');
    expect(tab).not.toContain("onClick={draft.revert}");
    expect(tab).not.toContain("@monaco-editor/react");
    // Clear all is not locked by the code right (G8 decision D4).
    expect(tab).toMatch(/icon="Eraser" disabled=\{saving \|\|/);
    expect(tab).not.toMatch(/icon="Eraser" disabled=\{locked/);
  });
  it("sends a file path or text nowhere but the two PUTs of draftFiles.ts (G8c, G16c-2)", () => {
    const lib = (f: string) => readFileSync(new URL(`../../../lib/studio/${f}`, here), "utf8");
    const calls = lib("draftFiles.ts");
    // Two writes, and no third. The first is the save of the whole map (G8c), with `?based_on=`.
    expect(calls.match(/method:\s*["'](?:POST|PUT|PATCH|DELETE)["']/g)).toEqual(['method: "PUT"', 'method: "PUT"']);
    expect(calls).toContain("?based_on=");
    const save = calls.slice(calls.indexOf("export async function saveFiles("), calls.indexOf("export function filesAsk("));
    expect(save.match(/method:/g)).toHaveLength(1);
    // The second is the compile result of one draft screen (G16c-2, `sendScreenCheck`), to
    // `/files/check` of the same package and nowhere else. It sends no file map. Its body is a
    // `CheckBody` from `checkBody` of `draftScreens.ts`: based_on, entry, compiler, runtime, ok and
    // errors. ⚠️ The error lines of a compile can quote pieces of file text, such as the code near
    // an error. `checkBody` strips hidden characters and caps them at 20 lines of 300 code points.
    // The gateway keeps them only for the owner, in the tenant Redis, for 7200 s.
    const sender = calls.slice(calls.indexOf("export async function sendScreenCheck("), calls.indexOf("export type SaveFilesResult"));
    expect(sender).toMatch(/^export async function sendScreenCheck\(pkg: string, body: CheckBody, /);
    expect(sender).toMatch(/fetchImpl\(`\/api\/studio\/packages\/\$\{encodeURIComponent\(pkg\)\}\/files\/check`, \{\s*method: "PUT"/);
    expect(sender.match(/method:/g)).toHaveLength(1);
    expect(sender.match(/fetchImpl\(/g)).toHaveLength(1);
    expect(sender).toContain("body: JSON.stringify(body)");
    // The one caller is the screen preview, and it sends only a body that `checkBody` made.
    // The sweep reads every source file, so a caller in a new file turns this red. It counts the name,
    // not the call, so an import under a second name turns it red too.
    const src = new URL("../../../", here);
    const users = readdirSync(src, { recursive: true, encoding: "utf8" })
      .map((f) => f.replaceAll("\\", "/"))
      .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f) && f !== "lib/studio/draftFiles.ts")
      .filter((f) => {
        const code = readFileSync(new URL(f, src), "utf8").replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, "");
        return /\bsendScreenCheck\b/.test(code);
      });
    // STU-CF-R2: the IDE has the second caller, `DraftScreenChecker`, which sends only a body that `checkBody` made.
    expect(users.sort()).toEqual(["app/studio/screen-preview/page.tsx", "components/studio/DraftScreenChecker.tsx"]);
    const preview = readFileSync(new URL("../screen-preview/page.tsx", here), "utf8");
    expect(preview.match(/sendScreenCheck\(/g)).toHaveLength(1);
    // STU-LAND (task 5554): `checkBody` makes the body. On the code-first fact `withRender` adds the paint verdict
    // (a flag and at most one cleaned line), and off it `compileOnly` drops that flag. Neither adds a path or file text.
    expect(preview).toMatch(/const made = checkBody\(outcome\.entry, basedOn, outcome\);/);
    expect(preview).toMatch(/const body = paint \? withRender\(made, paint\.painted, paint\.note\) : compileOnly\(made\);/);
    expect(preview).toMatch(/const offer = offerCheck\(sends\.current, body\);/);
    for (const f of ["useDraftFiles.ts", "draftFilesState.ts", "filePaths.ts"]) expect(lib(f)).not.toMatch(/\bfetch\(|XMLHttpRequest|sendBeacon|localStorage|sessionStorage/);
    expect(lib("useDraftFiles.ts")).toContain("useLeaveGuard(dirty");
    // No token and no secret in the client state.
    for (const f of ["draftFiles.ts", "draftFilesState.ts", "useDraftFiles.ts"]) expect(lib(f)).not.toMatch(/Authorization|Bearer|\btoken\b/i);
    expect(all).not.toMatch(/console\.(?:log|info|debug)\(/);
  });

  // ── ONE-1a: the one IDE, dark behind NEXT_PUBLIC_STUDIO_ONE_IDE ──
  it("reads the one IDE flag as the build-time public rule (ONE-1a)", () => {
    expect(page).toContain('const ONE_IDE = process.env.NEXT_PUBLIC_STUDIO_ONE_IDE === "1";');
  });
  it("flag off keeps TABS (ONE-1a)", () => {
    // The flag-off branch draws the same tab list as before, with the Files tab spliced in by the branch.
    expect(page).toMatch(/const TABS = \[\s*\{ id: "preview"[^\]]*id: "data"[^\]]*id: "views"[^\]]*\.\.\.\(APP_FRAME \? \[\{ id: "pages"[^\]]*\]\s*: \[\]\),\s*\{ id: "code"/);
    expect(page).toContain("<Tabs tabs={files.branch ? [...TABS.slice(0, -1), FILES_TAB, ...TABS.slice(-1)] : TABS}");
    // Flag off, the rail, the Explorer width and the panel are as before.
    expect(page).toContain('rail={{ open: explorerOpen, onToggle: () => setExplorerOpen((o) => !o), noun: "the explorer" }}');
    expect(page).toContain("w-60 shrink-0 overflow-y-auto border-r border-border");
    expect(page).toContain("useState(!ONE_IDE)");
  });
  it("flag on has no Data, Views, Pages or Code tab (ONE-1a)", () => {
    // The one tab source of the flag-on shell is `tabList`, which gives App and the open parts only.
    const shell = read("components/OneShell.tsx");
    expect(shell).toContain("<Tabs tabs={tabList(tabs)}");
    expect(shell).not.toMatch(/\bTABS\b|label: "(?:Data|Views|Pages|Code)"/);
    const layout = readFileSync(new URL("../../../lib/studio/oneIdeLayout.ts", here), "utf8");
    const list = layout.slice(layout.indexOf("export function tabList("), layout.indexOf("// ── The phone"));
    expect(list).not.toMatch(/"(?:Data|Views|Pages|Code)"/);
    expect(list).toContain('label: "App"');
    // Flag on, the body draws a form tab (ONE-4), app.json, the Files editor, or nothing for the App.
    expect(page).toContain('const tab = one ? (ideForm !== null ? "form" : ideTabs.active === JSON_TAB ? "code" : ideFile !== null || ideTabs.active === FILES_VIEW ? "files" : "preview") :');
    expect(page).toContain('{tab === "preview" && !one ? <PreviewTab');
  });
  it("draws the one IDE only with the flag, and gives a phone with no shell chat the page as before", () => {
    expect(page).toContain("const onePhone = ONE_IDE && isMobile && shellChatOn();");
    expect(page).toContain("const one = onePhone || (ONE_IDE && !isMobile);");
    expect(page).toContain("if (one) {");
    expect(page.match(/<OneShell /g)).toHaveLength(1);
  });
  it("folds the Files pane by the one key hook and keeps the fold per member (ONE-1a)", () => {
    expect(page).toContain("useIdeFoldKey(ONE_IDE && !isMobile, toggleFiles)");
    expect(page).toContain("writeFilesOpen(next)");
    expect(page).toContain("filesPick ?? (ONE_IDE ? readFilesOpen() : true)");
    expect(read("components/OneShell.tsx")).toContain("onPick={p.onPick} fullNames");
  });
  it("the tabs follow the file actions, and Add file opens the Files tab (ONE-1a)", () => {
    expect(page).toContain("if (ONE_IDE && picked !== seenPick) {");
    expect(page).toContain("setIdeTabs((s) => followSelected(s, seenPick, picked, filePaths));");
    expect(page).toContain('else if (p.tab === "files") { files.select(null); setIdeTabs(openFilesView); }');
    expect(page).toContain('onAddFile={() => pick({ object: null, tab: "files" })}');
  });
  it("gives the editor the language of the file only with the flag on (ONE-1a)", () => {
    expect(page).toContain("<FilesTab draft={files} languageOf={ONE_IDE ? monacoLanguage : undefined} compact={one} />");
  });
  it("names the fold key in the words of the platform (ONE-1a)", () => {
    expect(page).toContain("const foldKey = useFoldKeyLabel();");
    expect(page).toContain("noun: `the files (${foldKey})`");
    expect(page).not.toContain("(Ctrl+B)");
  });

  // ── STU-CF-R2: the shape of the one IDE ──
  it("holds the state, Tests, History and Share in the bar, and the outside kit in the menu", () => {
    const shell = read("components/OneShell.tsx");
    const bar = shell.slice(shell.indexOf("const tools = phone ? more"), shell.indexOf("return (\n    <div className=\"flex h-full min-h-0 flex-col\" data-one-ide"));
    // Task 6001: no Run button. The bar holds History and Share, and the tests only when the app has one.
    for (const word of ["testsShown", "NO_TESTS", "historyWords", "Share"]) expect(bar).toContain(word);
    expect(bar).not.toContain(">Run<");
    expect(bar).not.toContain("OUTSIDE_KIT");
    expect(bar).not.toMatch(/manifest/i);
    expect(page).toContain("{ label: OUTSIDE_KIT_LABEL, icon: \"Download\", onSelect: saveOutsideKit }");
    // On a phone, Restart, History and Share are in the "…" menu. Restart is in the menu on a desktop too.
    for (const row of ["restartItem,", "{ label: historyWords", '{ label: "Share"', "[restartItem, ...p.menu]"]) expect(shell).toContain(row);
  });
  it("puts the files first and folds the manifest into one Settings node that starts closed", () => {
    const shell = read("components/OneShell.tsx");
    expect(shell.indexOf("...fileOutline(paths)")).toBeGreaterThan(0);
    expect(shell.indexOf("...fileOutline(paths)")).toBeLessThan(shell.indexOf("settingsNode(p.manifest, { frame: p.frame });") + 200);
    expect(shell).toContain('useMemo(() => ["settings"], [])');
    expect(shell).not.toContain("buildOutline(");
  });
  it("keeps the newest change and its Undo, and the versions, in History", () => {
    expect(page).toContain("change={changeBar(false)} changed={change.landed !== null} versions={versions}");
    expect(page).toContain("bare undoStep");
    expect(read("components/ShellSheets.tsx")).toContain("{change}");
    expect(read("components/ShellSheets.tsx")).toContain("{versions}");
  });
  it("publishes from Share through the one dialog, with its block", () => {
    expect(page).toContain("publishBlock={block} onPublish={openPublish}");
    // Each app gets a page of its own, so the backup of one app never shows for another.
    expect(page).toContain("<Ide key={pkg} pkg={pkg} />");
    // S3f: a version that an agent prepared after the page opened comes first in the box.
    expect(page).toContain("void backups.fresh().then((id) => { if (mine === publishSeq.current) setPrepared(id); });");
    const sheets = read("components/ShellSheets.tsx");
    expect(sheets).toContain("disabled={block !== null}");
    expect(sheets).toContain('<InstallConsent pkg={pkg} scope="org" />');
  });
  it("runs a screen over the test door only (task 6001), and never leaves the IDE from it", () => {
    const stage = read("components/Stage.tsx");
    expect(stage).toContain("useTestDoor(");
    expect(stage).toContain("door={door} author onNavigate={STAY}");
    expect(stage).not.toMatch(/makeRefusingDoor|createLivePreviewDoor|createRealDoor/);
  });
  it("hands a picked part to the shell composer, unsent, and mounts no chat", () => {
    const shell = read("components/OneShell.tsx");
    expect(shell).toContain("openAssistant(phone ? { draft: selectDraft(label), mode: \"full\" } : { draft: selectDraft(label) })");
    expect(shell).not.toMatch(/openAssistant\(\{[^}]*\btext\b/);
  });
  it("shows the App and the strip on a phone through the shell bar, with no second bottom bar", () => {
    const shell = read("components/OneShell.tsx");
    expect(shell).toContain('window.addEventListener("cc-mobile-nav", onNav)');
    expect(shell).toContain("usePhoneBar(");
    expect(shell).toContain("rail={phone ? undefined : p.rail}");
  });

  // ── The phone: the App first ──
  it("opens a phone on the App, raises Mira only for a sent brief, and mounts no chat", () => {
    expect(page).toContain('if (sent && onePhone) openAssistant({ mode: "full" });');
    expect(page.match(/openAssistant\(\{ mode: "full" \}\)/g)).toHaveLength(1);
    expect(page).toContain('useState<PhoneView>("app")');
    expect(page).toContain("const problemsPanel = (");
    expect(page.match(/\? problemsPanel : null/g)).toHaveLength(1);
    expect(page.match(/<ProblemsPanel /g)).toHaveLength(2);
    expect(page).not.toMatch(/AgentChat/);
    expect(page).not.toContain("useAssistant(");
  });
  it("flag off keeps the phone page as before (ONE-1b)", () => {
    const off = page.slice(page.indexOf("  if (isMobile) {\n    // The Problems tab"), page.indexOf("  return (\n    <Frame title={draft.name} actions={actions}\n      rail="));
    expect(off).toContain("<Tabs tabs={phoneTabs} activeTab={phoneTab} onTabChange={setPhoneTab} variant=\"segmented\"");
    expect(off).not.toMatch(/phoneView|openAssistant/);
  });
  it("a pick shows the App on the phone (ONE-1b)", () => {
    expect(page).toContain('if (isMobile) setPhoneView("app");');
  });
});

// STU-CF-R2, the verifier findings that live in the page wiring.
describe("/studio/build: the one IDE and its leaves (STU-CF-R2)", () => {
  // F1. Mutation: call router.push from the menu with no question.
  it("asks before a menu item leaves the page", () => {
    expect(page).toContain("if (mayLeave(editor.dirty || files.dirty)) router.push(previewHref(pkg, object ?? undefined));");
    // Each move of the page, by name: Off (no app), after a delete, the same page with a new object, the same page
    // after a change of the Draft / Live switch (STU-RUN-2), and "Open app".
    expect(page.match(/router\.(?:push|replace)\([^;]*/g)?.map((m) => m.split("(")[1].split(/[,)]/)[0])).toEqual(
      ['"/studio"', '"/studio"', "buildHref", "`/studio/build?${qs}`", "previewHref"],
    );
    for (const part of parts) expect(part).not.toMatch(/router\.(?:push|replace)\(|location\.(?:assign|href\s*=)/);
  });

  // F6. Mutation: give the dock the clean name with the flag off.
  // STU-LAND (task 5554): the build mode of the dock is part of the one IDE, so with it off the
  // dock gets no build at all (`wiring.test.ts`). With it on, the dock gets the clean name.
  it("gives the dock the clean name, and only with the one IDE on", () => {
    expect(page).toContain('useAssistantBuild(ONE_IDE && !watch.off ? { pkg, name: !draft ? "" : cleanAppName(draft.name, draft.manifest) } : null);');
  });

  // F8. Mutation: drop the versions from the page as before, or the hide of the two tabs.
  it("keeps the versions in the page as before, and hides App and Files outside the one IDE", () => {
    expect(page).toMatch(/const explorer = \(\s*<>\s*<Explorer[^\n]*\/>\s*\{ONE_IDE \? <RevisionsPanel/);
    expect(page).toContain("const versions = one ? <RevisionsPanel");
    expect(page).toContain("{ONE_IDE ? <NoIdeTabs /> : null}");
    expect(page).toContain("usePhoneBar({ hide: [PHONE_APP_EVENT, PHONE_FILES_EVENT] });");
  });

  // F5 and F11. Mutation: give a fixed off line, or do not count a restore.
  it("names the Undo only when it is there, and counts a restore", () => {
    expect(page).toContain("offLine={versionsOffLine(change.landed !== null)}");
    expect(page).toContain("setRestores((n) => n + 1);");
    expect(page).toContain("restores={restores}");
    expect(read("components/OneShell.tsx")).toContain(
      'versionKey(`${draft.manifestHash ?? ""}|${picturesOf(draft.manifest) ?? ""}`, draft.liveVersion, files.state.loaded?.sha ?? null, p.restores)',
    );
  });
});
