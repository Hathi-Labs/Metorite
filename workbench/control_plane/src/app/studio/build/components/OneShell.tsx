"use client";

/**
 * The shape of the one Studio IDE (STU-CF-R2, task 5548, mockup 5B), behind
 * `NEXT_PUBLIC_STUDIO_ONE_IDE`.
 *
 * Reading this as: a developer tool for one app. The bar names the app, says whether it runs, and holds History
 * and Share (and Tests, once the app has a test). The files are on the left, the running app is the first tab in the
 * middle, a status strip is under it, and Mira is the shell's dock on the right (D87 to D89).
 *
 * Interaction: the member opens an app, and it already runs. The bar says "Running", "Updating…" while a save
 * compiles, or "Stopped" with one plain sentence and a Restart button. The member presses the buttons of the app on
 * test data, picks a file or a part of the app, and asks Mira. The files then read "new" or "changed", the app runs
 * the new files, and the strip says whether the console is clean, how many problems wait and how long the compile took.
 * There is no Run button (task 6001): the app always runs, and Restart is in the "…" menu too.
 *
 * STU-RUN-2 (task 6019): the switch over the app picks Draft, the newest code on test data, or Live, the published
 * version on the real data (`AppViewBar`, `lib/studio/draftLive.ts`). The state of the run is about the app on the
 * screen. The console, the compile and Select are about the draft, so Live shows none of them.
 *
 * On a phone, App and Files are tabs of the shell's phone bar, Mira is the shell's own tab there, and
 * Restart, History and Share are in the "…" menu.
 *
 * The page (`../page.tsx`) holds the draft, the editor and the saves. This file draws them. It makes no
 * call that writes, mounts no chat and binds no key.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { CcConsoleEvent } from "@/app/build/apps/lib/ccBridge";
import { AppTopBar } from "@/components/AppTopBar";
import LogoMenu from "@/components/studio/LogoMenu";
import Tabs from "@/components/Tabs";
import CardMenu, { type CardMenuItem } from "@/components/studio/CardMenu";
import { CODE_SCREENS_ON } from "@/components/studio/CodeScreenCell";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { openAssistant } from "@/lib/shell/assistant";
import { usePhoneBar } from "@/lib/shell/phoneBarEvent";
import { useStudioArtOn, useStudioCodeFirstOn, useStudioLogoOn } from "@/lib/shell/shellPrefs";
import { fileOutline, settingsNode, type OutlineNode } from "@/lib/studio/buildOutline";
import {
  EMPTY_AFTER_MS, FILES_FAILED, FILES_LOADING, FILES_WAITING, NO_FRAME, blankLate, NO_TESTS, NO_TESTS_HINT, cleanAppName, compileWords, consoleLine, filesRead,
  hasTests, ideScreens, problemsWords, runState, selectDraft, stagePage, stagePages, stageState, stateLabel, treeLine, versionKey, withFact,
  APP_PAGE, type FrameFacts,
} from "@/lib/studio/ideShell";
import { accentForHue } from "@/lib/statusAccent";
import type { ScreenFact } from "@/components/studio/screenFact";
import {
  APP_TAB, JSON_TAB, PHONE_APP_EVENT, PHONE_FILES_EVENT, tabFile, tabForm, tabList,
  type IdeTabs, type PhoneView,
} from "@/lib/studio/oneIdeLayout";
import type { PackageDraft } from "@/lib/studio/packageDraft";
import { listRevisions } from "@/lib/studio/revisions";
import type { DraftFiles } from "@/lib/studio/useDraftFiles";
import { useScreenCompile } from "@/lib/studio/useScreenCompile";
import { useTurnMarks } from "@/lib/studio/useTurnMarks";

import Explorer, { type ExplorerProps } from "./Explorer";
import ProblemsPanel, { type ProblemsPanelProps } from "./ProblemsPanel";
import { HistorySheet, ShareSheet } from "./ShellSheets";
import type { LiveRead } from "./LiveApp";
import Stage, { type StageDevice } from "./Stage";
import GraphicsSheet from "@/components/studio/GraphicsSheet";
import { graphicsOf } from "@/lib/studio/artApi";
import { draftDiffers, draftHashes, getVersionHashes, picturesOf, pickFor, shownView, type AppView, type ViewPick } from "@/lib/studio/draftLive";
import { useCachedResource } from "@/lib/useCachedResource";

export interface OneShellProps {
  pkg: string;
  /** The stored draft. */
  draft: PackageDraft;
  /** The working copy, which the app frame and Settings draw. */
  manifest: unknown;
  hash: string;
  /** True with no unsaved edit. */
  live: boolean;
  /** The Pages and Rail parts of the app frame are on. */
  frame: boolean;
  /** The files are on for this build (`NEXT_PUBLIC_STUDIO_FILES`). */
  filesOn: boolean;
  /** The count of the restores of this visit, so the version count reads again after one. */
  restores: number;
  object: string | null;
  onObject: (name: string) => void;
  files: DraftFiles;
  tabs: IdeTabs;
  onTab: (id: string) => void;
  onCloseTab: (id: string) => void;
  onPick: ExplorerProps["onPick"];
  onAddFile: () => void;
  /** The body of the tab in front, when it is not the App. */
  editor: React.ReactNode;
  /** The edit bar and the lines of the page. */
  bars: React.ReactNode;
  panel: Omit<ProblemsPanelProps, "open" | "onToggle" | "fill">;
  problemCount: number;
  problemsOpen: boolean;
  onProblemsOpen: (open: boolean) => void;
  /** The newest change with its Undo, and the versions: both go in History. */
  change: React.ReactNode;
  changed: boolean;
  versions: React.ReactNode;
  publishBlock: string | null;
  onPublish: () => void;
  onRun: () => void;
  /** STU-RUN-2: the Draft / Live switch moved. The page drops the record and the filters of the other view. */
  onAppView: () => void;
  /** A logo or a graphic was kept or deleted: read the draft again. */
  onLogoChanged: () => void;
  menu: readonly CardMenuItem[];
  menuBusy: boolean;
  rail: { open: boolean; onToggle: () => void; noun: string };
  phone: boolean;
  view: PhoneView;
  onView: (view: PhoneView) => void;
  dialogs: React.ReactNode;
}

/** What the Live view said about itself, for one version and one start. */
interface LiveSeen { key: string; read: LiveRead; frame: FrameFacts }

/** The count of the versions for the History button: "6", or "20+" with more to load. Null: none to show. */
function useVersionCount(pkg: string, key: string): string | null {
  const [count, setCount] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    void listRevisions(pkg, null).then((r) => {
      if (!alive) return;
      setCount(r.kind === "page" && r.page.revisions.length ? `${r.page.revisions.length}${r.page.nextBefore === null ? "" : "+"}` : null);
    });
    return () => { alive = false; };
  }, [pkg, key]);
  return count;
}

const DEVICES: { id: StageDevice; label: string; icon: string }[] = [
  { id: "desktop", label: "Desktop", icon: "Monitor" },
  { id: "phone", label: "Phone", icon: "Smartphone" },
];

const NO_LOGS: readonly CcConsoleEvent[] = [];

export default function OneShell(p: OneShellProps) {
  const { pkg, draft, files, tabs, phone } = p;
  const name = cleanAppName(draft.name, draft.manifest);
  const stamped = (draft.manifest as { logo?: unknown } | null)?.logo;
  const logoStamp = typeof stamped === "string" ? stamped : null;
  // STU-LOGO: the menu shows only for an org on STUDIO_LOGO_ORGS. Off, the bar is main's: no Generate, no Upload.
  const logoOn = useStudioLogoOn();
  // STU-ART-4: the graphics of the app, for an org on STUDIO_ART_ORGS. Off, the tree is main's.
  const artOn = useStudioArtOn();
  // Open for one app only: a move to another app closes the sheet, and no act of it reaches the new app.
  const [graphicsFor, setGraphicsFor] = useState<string | null>(null);
  if (graphicsFor !== null && graphicsFor !== pkg) setGraphicsFor(null);
  const graphicsCount = graphicsOf(draft.manifest).length;

  // The running app draws the STORED files, so typing in a file does not restart it.
  const stored = files.state.loaded?.files;
  // STU-LAND (task 5554): the folder shape of a screen runs only for a code-first org. Off, main's flat shape.
  const codeFirst = useStudioCodeFirstOn();
  const screens = useMemo(() => ideScreens(stored ?? {}, codeFirst), [stored, codeFirst]);
  const pages = useMemo(() => stagePages(p.manifest, screens), [p.manifest, screens]);
  const [pickedPage, setPickedPage] = useState<string | null>(null);
  const page = stagePage(pages, pickedPage);
  // The strip compiles on its own, in this browser. The check that Mira reads is `DraftScreenChecker`.
  const compile = useScreenCompile(screens, CODE_SCREENS_ON);
  const { marks, building } = useTurnMarks(pkg, files);
  const read = filesRead(p.filesOn, files.state.load);
  const stage = stageState(read, page, p.manifest);

  const [device, setDevice] = useState<StageDevice>("desktop");
  const [selecting, setSelecting] = useState(false);
  // STU-RUN-2: Draft at first. A version never changes, so one read of its hashes is enough.
  const [heldPick, setHeldPick] = useState<ViewPick>({ pkg, view: "draft" });
  // The page keeps this part when the address moves to another app, so the pick of the old app goes here.
  const viewPick = pickFor(heldPick, pkg);
  if (viewPick !== heldPick) setHeldPick(viewPick);
  const appView = shownView(viewPick.view, draft.liveVersion);
  const onView = (next: AppView) => {
    if (next === appView) return;
    setSelecting(false);
    setHeldPick({ pkg, view: next });
    p.onAppView();
  };
  const liveHashes = useCachedResource(
    draft.liveVersion === null ? null : `studio:version-hashes:${pkg}:${draft.liveVersion}`,
    () => getVersionHashes(pkg, draft.liveVersion as number), { revalidateOnFocus: false },
  );
  const differs = draftDiffers(draftHashes(draft.manifestHash, p.filesOn, files.state.loaded, draft.manifest), liveHashes.data ?? null);
  const [runKey, setRunKey] = useState(0);
  const [sheet, setSheet] = useState<"history" | "share" | null>(null);
  const versionCount = useVersionCount(pkg, versionKey(`${draft.manifestHash ?? ""}|${picturesOf(draft.manifest) ?? ""}`, draft.liveVersion, files.state.loaded?.sha ?? null, p.restores));

  // The console of the screen on the stage. A new screen, new files or Run start it empty.
  const logKey = `${page}:${files.state.loaded?.sha ?? ""}:${runKey}`;
  const [logs, setLogs] = useState<{ key: string; list: CcConsoleEvent[] }>({ key: "", list: [] });
  const entries = logs.key === logKey ? logs.list : NO_LOGS;
  const onConsole = (e: CcConsoleEvent) =>
    setLogs((l) => ({ key: logKey, list: [...(l.key === logKey ? l.list : []), e].slice(-100) }));
  const [consoleOpen, setConsoleOpen] = useState(false);
  const inDraft = appView === "draft";
  // The live app is in front: the tab of the app, on Live. An open file is always of the draft.
  const onLive = tabs.active === APP_TAB && !inDraft;
  const listening = !onLive && stage === "run" && page !== APP_PAGE && CODE_SCREENS_ON;
  const consoleText = listening ? consoleLine(entries.length, compile.phase) : null;

  const compileProblems = useMemo(
    () => compile.errors.map((message) => ({ severity: "error" as const, path: message.split(/[: ]/)[0], message })),
    [compile.errors],
  );
  const problems = useMemo(() => [...p.panel.problems, ...compileProblems], [p.panel.problems, compileProblems]);
  const problemCount = p.problemCount + compileProblems.length;

  const active = tabs.active;
  const onApp = active === APP_TAB;
  // Task 6001: what the frame on the stage told the page. A new screen, new files or a restart start it empty.
  const [facts, setFacts] = useState<{ key: string; list: FrameFacts }>({ key: "", list: NO_FRAME });
  const onFact = useCallback((fact: ScreenFact) => {
    setFacts((cur) => ({ key: logKey, list: withFact(cur.key === logKey ? cur.list : NO_FRAME, fact, Date.now()) }));
  }, [logKey]);
  const frameNow = facts.key === logKey ? facts.list : NO_FRAME;
  // Task 6001: a frame that drew nothing stays "Running". After a while, a quiet line says so. A later paint ends it.
  const [clock, setClock] = useState(0);
  const waitingBlank = frameNow.painted === false && frameNow.blankAt != null;
  useEffect(() => {
    if (!waitingBlank) return;
    const t = setTimeout(() => setClock(Date.now()), EMPTY_AFTER_MS + 50);
    return () => clearTimeout(t);
  }, [waitingBlank, frameNow.blankAt]);
  // STU-RUN-2: the same question about the live app, so the bar always answers "does it run" for the app on screen.
  const liveKey = `${pkg}:${draft.liveVersion}:${runKey}`;
  const [liveSeen, setLiveSeen] = useState<LiveSeen>({ key: "", read: "loading", frame: NO_FRAME });
  const liveNow = liveSeen.key === liveKey ? liveSeen : { key: liveKey, read: "loading" as const, frame: NO_FRAME };
  const onLiveRead = useCallback((read: LiveRead) => {
    setLiveSeen((cur) => ({ key: liveKey, read, frame: cur.key === liveKey ? cur.frame : NO_FRAME }));
  }, [liveKey]);
  const onLiveFact = useCallback((fact: ScreenFact) => {
    setLiveSeen((cur) => ({ key: liveKey, read: cur.key === liveKey ? cur.read : "loading", frame: withFact(cur.key === liveKey ? cur.frame : NO_FRAME, fact, Date.now()) }));
  }, [liveKey]);
  const running = !inDraft ? runState({
    stage: liveNow.read === "ready" ? "run" : liveNow.read, compile: "off", frame: liveNow.frame, onScreen: false,
  }) : runState({
    stage, compile: compile.phase, frame: frameNow,
    onScreen: page !== null && page !== APP_PAGE && CODE_SCREENS_ON,
    blankLate: blankLate(frameNow.painted, frameNow.blankAt ?? null, clock),
  });
  // Task 6001: the state of the app, with a dot in the colour of the state. The words say it too, so colour is no lone signal.
  const dot = running.kind ? accentForHue(running.kind === "running" ? "green" : running.kind === "updating" ? "amber" : "red").dot : "";
  const runBadge = running.kind ? (
    <span role="status" data-run-state={running.kind} className="inline-flex items-center gap-1.5 text-xs text-foreground">
      <span aria-hidden className={`inline-block h-2 w-2 shrink-0 rounded-full ${dot}`} />
      {running.label}
    </span>
  ) : null;
  const restart = () => { setRunKey((k) => k + 1); setSelecting(false); setLogs({ key: "", list: [] }); p.onRun(); };
  const pickPart = (label: string) => {
    setSelecting(false);
    // The shell's one seam for words that wait in the composer (D89). Nothing is sent.
    openAssistant(phone ? { draft: selectDraft(label), mode: "full" } : { draft: selectDraft(label) });
  };

  // Phone: the bar of the shell holds App and Files. The ref keeps the one listener current.
  usePhoneBar({ active: phone ? (p.view === "files" ? PHONE_FILES_EVENT : PHONE_APP_EVENT) : null });
  const nav = useRef({ onView: p.onView, onTab: p.onTab });
  useEffect(() => { nav.current = { onView: p.onView, onTab: p.onTab }; });
  useEffect(() => {
    const onNav = (e: Event) => {
      // The two events of the Studio IDE entry of `phoneBar.ts`, each one written out. The fence "every tab
      // goes somewhere" of `phoneBar.test.ts` finds them here, so a changed event turns it red.
      const detail = (e as CustomEvent<unknown>).detail;
      const view: PhoneView | null = detail === "studio-ide-app" ? "app" : detail === "studio-ide-files" ? "files" : null;
      if (!view) return;
      nav.current.onView(view);
      if (view === "app") nav.current.onTab(APP_TAB);
    };
    window.addEventListener("cc-mobile-nav", onNav);
    return () => window.removeEventListener("cc-mobile-nav", onNav);
  }, []);

  // The left pane: the files first, then app.json, then the one Settings node.
  const paths = useMemo(() => (files.branch ? Object.keys(files.files) : []), [files.branch, files.files]);
  const nodes = useMemo((): OutlineNode[] => {
    const settings = settingsNode(p.manifest, { frame: p.frame });
    return [
      ...fileOutline(paths),
      { id: "app-json", kind: "code", label: "app.json", tab: "code" },
      ...(settings ? [settings] : []),
    ];
  }, [paths, p.manifest, p.frame]);
  const startClosed = useMemo(() => ["settings"], []);

  const line = treeLine(read, paths.length);
  // Task 6001: "No tests yet" shows only for an app that has a test. With none, it told the member nothing to do.
  const testsShown = hasTests(paths);

  const tree = (
    <div className="flex min-h-0 flex-1 flex-col" data-files-pane>
      <div className="flex shrink-0 items-center gap-1 px-3 pt-2">
        <h2 className="flex-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Files</h2>
        {files.branch && !files.locked ? (
          <Button variant="ghost" size="icon-xs" icon="FilePlus" aria-label="Add file" title="Add file" onClick={p.onAddFile} />
        ) : null}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-1">
        {line === "loading" ? <p role="status" className="px-2 py-2 text-xs text-muted-foreground">{FILES_LOADING}</p> : null}
        {line === "failed" ? (
          <div role="alert" className="flex flex-wrap items-center gap-2 px-2 py-2 text-xs text-destructive">
            <span>{FILES_FAILED}</span>
            <Button variant="secondary" size="sm" icon="RefreshCw" onClick={files.reload}>Retry</Button>
          </div>
        ) : null}
        {line === "waiting" ? <p role="status" className="px-2 py-2 text-xs text-muted-foreground">{FILES_WAITING}</p> : null}
        <Explorer outline={{ root: null, hint: null }} nodes={nodes} startClosed={startClosed} marks={marks}
          selectedObject={null} selectedFile={tabFile(active)} onPick={p.onPick} fullNames />
      </div>
      {artOn ? (
        <div className="shrink-0 border-t border-border p-1">
          <Button variant="ghost" size="sm" icon="Image" className="w-full justify-start" aria-haspopup="dialog" data-graphics-row
            onClick={() => setGraphicsFor(pkg)}>
            {graphicsCount ? `Graphics · ${graphicsCount}` : "Graphics"}
          </Button>
        </div>
      ) : null}
    </div>
  );

  const stageControls = onApp && (!inDraft || (stage === "run" && page !== null)) ? (
    <div className="flex shrink-0 items-center gap-0.5" role="group" aria-label="Preview">
      {inDraft && page !== null && pages.length > 1 ? (
        <SelectButton label="Screen" value={page} widthClass="w-36" options={pages.map((x) => ({ value: x.id, label: x.label }))}
          onChange={setPickedPage} />
      ) : null}
      {phone ? null : DEVICES.map((d) => (
        <Button key={d.id} variant="ghost" size="sm" icon={d.icon} selected={device === d.id} aria-pressed={device === d.id}
          onClick={() => setDevice(d.id)}>
          {d.label}
        </Button>
      ))}
      {inDraft ? (
        <Button variant="ghost" size={phone ? "icon-sm" : "sm"} icon="MousePointerClick" selected={selecting} aria-pressed={selecting}
          aria-label="Select a part of the app" title="Select a part of the app, then ask Mira about it"
          onClick={() => setSelecting((s) => !s)}>
          {phone ? null : "Select"}
        </Button>
      ) : null}
    </div>
  ) : null;

  const closeName = tabForm(active)?.name ?? tabFile(active) ?? (active === JSON_TAB ? "app.json" : "Files");
  const compiled = onLive ? null : compileWords(compile);
  // Live says nothing of the draft: no console, no problems and no compile. With nothing to say, the strip goes.
  const strip = onLive && !phone && !building ? null : (
    <div className="flex shrink-0 flex-wrap items-center gap-1 border-t border-border bg-card/40 px-2 py-0.5" data-status-strip>
      {phone && runBadge ? <span className="px-2">{runBadge}</span> : null}
      {consoleText ? (
        <Button variant="ghost" size="sm" icon={entries.length ? "CircleAlert" : "CircleCheck"} aria-expanded={consoleOpen}
          onClick={() => setConsoleOpen((o) => !o)}>
          <span className={entries.length ? "text-destructive" : "text-success"}>{consoleText}</span>
        </Button>
      ) : null}
      {onLive ? null : (
        <Button variant="ghost" size="sm" aria-expanded={p.problemsOpen && problemCount > 0} disabled={problemCount === 0 && !p.panel.failure}
          onClick={() => p.onProblemsOpen(!p.problemsOpen)}>
          <span className={problemCount ? "text-warning" : undefined}>{problemsWords(problemCount)}</span>
        </Button>
      )}
      {compiled ? (
        <span role="status" className={`px-2 text-[11px] ${compile.phase === "failed" ? "text-destructive" : "text-muted-foreground"}`}>
          {compiled}
        </span>
      ) : null}
      {building ? <span role="status" className="ml-auto px-2 text-[11px] text-muted-foreground">Mira is working…</span> : null}
    </div>
  );

  const middle = (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex flex-wrap items-end gap-1 border-b border-border pr-2">
        <Tabs tabs={tabList(tabs)} activeTab={active} variant="underline" chrome="inline" className="min-w-0 flex-1 px-2 pt-1"
          onTabChange={p.onTab} />
        <div className="flex items-center gap-1 py-1">
          {stageControls}
          {onApp ? null : (
            <Button variant="ghost" size="icon-xs" icon="X" aria-label={`Close ${closeName}`} title={`Close ${closeName}`}
              onClick={() => p.onCloseTab(active)} />
          )}
        </div>
      </div>
      {p.bars}
      {running.kind === "stopped" && onApp ? (
        <div role="alert" data-run-stopped className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border bg-card px-3 py-1.5 text-sm text-foreground">
          <span className="min-w-0 flex-1">{running.reason}</span>
          <Button variant="secondary" size="sm" icon="RotateCcw" onClick={restart}>Restart</Button>
        </div>
      ) : null}
      {running.note && onApp ? (
        <p role="status" data-run-empty className="shrink-0 border-b border-border px-3 py-1 text-xs text-muted-foreground">{running.note}</p>
      ) : null}
      {/* The app stays mounted while a file is open, so its state is there on the way back. */}
      <div className={onApp ? "flex min-h-0 flex-1 flex-col" : "hidden"}>
        <Stage pkg={pkg} manifest={p.manifest} hash={p.hash} filesKey={files.state.loaded?.sha ?? null} live={p.live} object={p.object} onObject={p.onObject}
          page={stage === "run" ? page : null} status={stage === "loading" || stage === "failed" ? stage : null} onRetry={files.reload}
          screens={screens} screensOn={CODE_SCREENS_ON} device={phone ? "desktop" : device} runKey={runKey}
          selecting={selecting} onSelected={pickPart} onConsole={onConsole} onFact={onFact}
          view={appView} onView={onView} liveVersion={draft.liveVersion} differs={differs}
          publishBlock={p.publishBlock} onPublish={p.onPublish} onLiveRead={onLiveRead} onLiveFact={onLiveFact} />
      </div>
      {onApp ? null : <div className="flex min-h-0 flex-1 flex-col">{p.editor}</div>}
      {consoleOpen && consoleText ? (
        <div className="max-h-36 shrink-0 overflow-y-auto border-t border-border px-3 py-1.5 font-mono text-[11px]" data-console>
          {entries.length === 0 ? <p className="text-muted-foreground">The console is empty.</p> : entries.map((e, i) => (
            <p key={i} className={`whitespace-pre-wrap break-words ${e.level === "error" ? "text-destructive" : "text-muted-foreground"}`}>
              {e.message}
            </p>
          ))}
        </div>
      ) : null}
      {!onLive && p.problemsOpen && (problemCount > 0 || p.panel.failure) ? (
        <ProblemsPanel {...p.panel} problems={problems} open onToggle={() => p.onProblemsOpen(false)} />
      ) : null}
      {strip}
    </div>
  );

  const title = (
    <>
      {logoOn ? <LogoMenu key={pkg} pkg={pkg} name={name} stamp={logoStamp} onChanged={p.onLogoChanged} /> : null}
      {name}
    </>
  );
  const published = draft.liveVersion !== null;
  // The switch over the app names the version. One name on the screen: the badge shows where the switch does not.
  const switchShown = onApp && !(phone && p.view === "files") && (published || (stage === "run" && page !== null));
  const state = (
    <span className="inline-flex items-center gap-2">
      {phone ? null : runBadge}
      {switchShown ? null : <Badge tone={published ? "success" : "neutral"} size="xs">{stateLabel(draft.liveVersion)}</Badge>}
    </span>
  );
  const historyWords = versionCount ? `History · ${versionCount}` : "History";
  const restartItem: CardMenuItem = { label: "Restart", icon: "RotateCcw", onSelect: restart };
  const items: CardMenuItem[] = phone
    ? [
      restartItem,
      { label: historyWords, icon: "History", onSelect: () => setSheet("history") },
      { label: "Share", icon: "Share2", onSelect: () => setSheet("share") },
      ...p.menu,
    ]
    : [restartItem, ...p.menu];
  const more = <CardMenu name={name} busy={p.menuBusy} items={items} />;
  const tools = phone ? more : (
    <>
      {testsShown ? <Badge tone="neutral" size="sm" icon="FlaskConical" title={NO_TESTS_HINT}>{NO_TESTS}</Badge> : null}
      <Button variant="secondary" size="sm" icon="History" aria-haspopup="dialog" onClick={() => setSheet("history")}
        title={p.changed ? "A change landed. See it, and undo it." : "The versions of this app"}>
        {historyWords}
        {p.changed ? <span aria-hidden data-change-dot className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-primary" /> : null}
      </Button>
      <Button size="sm" icon="Share2" aria-haspopup="dialog" onClick={() => setSheet("share")}>Share</Button>
      {more}
    </>
  );

  return (
    <div className="flex h-full min-h-0 flex-col" data-one-ide={phone ? "phone" : "wide"}>
      <AppTopBar title={title} subtitle={state} icon={null} back={{ href: "/studio", label: "Back to Studio" }}
        rail={phone ? undefined : p.rail} tools={tools} />
      {phone ? (
        <div className="flex min-h-0 flex-1 flex-col">
          {p.view === "files" ? tree : middle}
        </div>
      ) : (
        <div className="flex min-h-0 min-w-0 flex-1">
          {p.rail.open ? (
            <aside aria-label="Files" className="flex w-56 shrink-0 flex-col border-r border-border bg-card/40">{tree}</aside>
          ) : null}
          {middle}
        </div>
      )}
      <HistorySheet open={sheet === "history"} phone={phone} onClose={() => setSheet(null)} change={p.change} versions={p.versions} />
      <ShareSheet open={sheet === "share"} phone={phone} onClose={() => setSheet(null)} pkg={pkg} liveVersion={draft.liveVersion}
        block={p.publishBlock} onPublish={() => { setSheet(null); p.onPublish(); }} />
      {artOn ? (
        <GraphicsSheet key={pkg} open={graphicsFor === pkg} phone={phone} onClose={() => setGraphicsFor(null)} pkg={pkg}
          manifest={draft.manifest} onChanged={p.onLogoChanged} />
      ) : null}
      {p.dialogs}
    </div>
  );
}
