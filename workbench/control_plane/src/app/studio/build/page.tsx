"use client";

/**
 * /studio/build — the Studio IDE (`ai_studio.md` §6.3, slice G3a).
 *
 * Reading this as: a full-page app view under `AppTopBar` with a back link, like
 * `/studio/package-preview`. Three columns: the Explorer on the left, the editor in the centre
 * (Preview, Data, Views and Code tabs, with the Problems panel below), and the shell's own
 * assistant dock on the right.
 *
 * Interaction: the member opens an app in the IDE, picks a part in the Explorer, and edits it in a
 * tab (G3c): a field in Data, a view in Views, the JSON in Code. The bar shows "Unsaved changes"
 * with Save and Revert, and Save sends the draft through the one save (`draftSave.ts`, the route
 * that `studio_save` uses). They ask Mira in the dock. The dock holds the facts of this page (the
 * package id, the STORED draft and its hash), so Mira edits THIS app, and a save of the member
 * moves the hash that her next save uses. When her run ends, the page reads the draft again and
 * the Explorer, the Preview and the Problems follow. A poll never replaces an unsaved edit.
 *
 * I8a: the Problems panel opens with one line for each connection that the stored draft names. A
 * missing one has Connect, which opens a sheet and then the connect page of the owning app, with the
 * way back to this page (`ConnectSheet.tsx`). The page reads the lines again after each save, and on
 * the return, so a met connection reads "connected".
 *
 * G5: a change bar above the tabs says what the newest change in the draft did, in plain words, with
 * a one-step Undo through the same save. Publish is in the top bar: its dialog lists what changes in
 * the LIVE app, then sends the stored draft with its hash. The bar is in the IDE and not in the dock,
 * because the dock is the shell's one seam (D89).
 *
 * ONE-1a (dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`): the one IDE. STU-CF-R2 (task 5548) gives it its
 * shape, which `components/OneShell.tsx` draws: Run, Tests, History and Share in the bar, the files
 * on the left, the running app as the first tab, a status strip, and the shell's dock. This page holds
 * the draft, the editor and the saves, and hands them to the shell. Flag off, the page is as before.
 *
 * ONE-4 (flag on only): a click on an object, a view or a declared page opens it as a form tab, with
 * the switch "Visual | Code" (`FileFormTab.tsx`). Visual is the form of the old Data, Views or Pages
 * tab. Code is the JSON of that part. Both sides edit the one working copy, and the one save sends it.
 *
 * The shell is ONE seam (D89). The page mounts no chat, no palette and no bell. Its one key
 * handler is `useIdeFoldKey` (ONE-1a, flag on only), a local key of this page that never reads K.
 * It publishes facts with `useAssistantFacts` and asks the shell to open its dock.
 * It is no pane, so `nav.ts` does not list it, and the access gate of `/studio` covers it.
 * An org outside `STUDIO_ORGS` gets 404 from the gateway, and the page shows "not on".
 */
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import CardMenu from "@/components/studio/CardMenu";
import BackupsSheet, { useDataBackups } from "@/components/studio/BackupsPanel";
import { usePackageDelete } from "@/components/studio/usePackageDelete";
import { invalidate } from "@/lib/dataCache";
import RecordsStatus from "@/components/studio/RecordsStatus";
import RevisionsPanel from "@/components/studio/RevisionsPanel";
import DraftScreenChecker from "@/components/studio/DraftScreenChecker";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { useIdeFileOpener } from "@/lib/studio/ideFileOpener";
import { CODE_SCREENS_ON } from "@/components/studio/CodeScreenCell";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Tabs from "@/components/Tabs";
import { useOptionalSidebarFold } from "@/components/SidebarFold";
import { autoFoldEnabled } from "@/lib/sidebarFold";
import { useCachedResource } from "@/lib/useCachedResource";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { useViewMode } from "@/components/ViewModeProvider";
import { DOCK_MIN_VIEWPORT, assistantState, dockFoldsNav, currentAssistantFacts, openAssistant, useAssistantBuild, useAssistantFacts } from "@/lib/shell/assistant";
import { sendHeldBrief } from "@/lib/studio/buildHandoff";
import { buildOutline, type OutlineTab } from "@/lib/studio/buildOutline";
import { connectPanel, connectionsKey, getConnections, phoneProblemsCount, type ConnectionRow } from "@/lib/studio/connect";
import type { Reveal } from "@/lib/studio/codeReveal";
import type { Problem } from "@/lib/studio/draftProblems";
import { checkDraft } from "@/lib/studio/draftProblems";
import { PendingTextContext } from "@/lib/studio/pendingText";
import { useDraftEditor } from "@/lib/studio/useDraftEditor";
import { useDraftFiles } from "@/lib/studio/useDraftFiles";
import { sortedPaths } from "@/lib/studio/draftFiles";
import type { LiveObject } from "@/lib/studio/draftEdit";
import { applyRestored, filesBasedOnFor } from "@/lib/studio/revisions";
import { useDraftWatch } from "@/lib/studio/draftWatch";
import { useLandedChange } from "@/lib/studio/useLandedChange";
import { filesSeenFor, publishBlock } from "@/lib/studio/publish";
import { ideFacts } from "@/lib/studio/ideFacts";
import { cleanAppName, isEmptyHint, versionsOffLine } from "@/lib/studio/ideShell";
import { clearFoldMark, foldMarked, foldOnOpen, markFolded, restoreOnLeave } from "@/lib/studio/ideFold";
import { APP_TAB, closeTab, dropFiles, FILES_VIEW, followSelected, formSide, initialTabs, JSON_TAB, keepFiles, keepForms, openFile, openFilesView, openForm, openJson, PHONE_APP_EVENT, PHONE_FILES_EVENT, readFilesOpen, setFormSide, showTab, tabFile, tabForm, writeFilesOpen, type PhoneView } from "@/lib/studio/oneIdeLayout";
import { usePhoneBar } from "@/lib/shell/phoneBarEvent";
import { mayLeave } from "@/lib/studio/useLeaveGuard";
import { partKey, partKeys, partOfKey, type FormPart } from "@/lib/studio/fileForms";
import { heldPart } from "@/lib/studio/draftEditor";
import { useFoldKeyLabel, useIdeFoldKey } from "@/lib/studio/useIdeFoldKey";
import { monacoLanguage } from "@/lib/code/monacoLanguage";
import { buildHref, draftHash, type PackageDraft } from "@/lib/studio/packageDraft";
import { OPEN_LIVE_APP, switchedQuery } from "@/lib/studio/draftLive";
import { previewHref } from "@/lib/studio/packagePreview";
import { OUTSIDE_KIT_HREF, OUTSIDE_KIT_LABEL, OUTSIDE_KIT_TITLE, outsideKitFileName } from "@/lib/studio/outsideKit/download";

import CodeTab from "./components/CodeTab";
import DataTab from "./components/DataTab";
import EditBar from "./components/EditBar";
import FileFormTab from "./components/FileFormTab";
import FilesTab from "./components/FilesTab";
import Explorer from "./components/Explorer";
import OneShell from "./components/OneShell";
import PagesTab from "./components/PagesTab";
import PreviewTab from "./components/PreviewTab";
import PublishDialog from "./components/PublishDialog";
import ChangeBar from "./components/ChangeBar";
import ProblemsPanel from "./components/ProblemsPanel";
import ViewsTab from "./components/ViewsTab";

// AF-8b-2: the Pages tab and the Pages branch show only under the app frame flag, the same inline const as the preview page.
const APP_FRAME = process.env.NEXT_PUBLIC_STUDIO_APP_FRAME === "1";
const TABS = [
  { id: "preview", label: "Preview", icon: "Eye" },
  { id: "data", label: "Data", icon: "Table" },
  { id: "views", label: "Views", icon: "LayoutGrid" },
  ...(APP_FRAME ? [{ id: "pages", label: "Pages", icon: "Layers" }] : []),
  { id: "code", label: "Code", icon: "Code" },
];
// G8c: the Files branch and tab are dark behind a build-time flag, default off (D145, D218). The owner approves the flip.
const FILES_ON = process.env.NEXT_PUBLIC_STUDIO_FILES === "1";
// G8c: the Files tab shows only while the Files branch does: the draft holds files, or the member may write them.
const FILES_TAB = { id: "files", label: "Files", icon: "FileCode" };
// ONE-1a: the one IDE is dark behind a build-time flag, default off (D145, D218). The owner approves the flip.
// It shows files only while the Files branch shows, so with NEXT_PUBLIC_STUDIO_FILES off the pane holds app.json and Settings.
const ONE_IDE = process.env.NEXT_PUBLIC_STUDIO_ONE_IDE === "1";
const PHONE_TABS = [
  { id: "explorer", label: "Explorer", icon: "ListTree" },
  { id: "editor", label: "Editor", icon: "PanelsTopLeft" },
  { id: "problems", label: "Problems", icon: "CircleAlert" },
];

/** ONE-6: the outside kit as a download, from the "…" menu of the one IDE. */
function saveOutsideKit() {
  const a = document.createElement("a");
  a.href = OUTSIDE_KIT_HREF;
  a.download = outsideKitFileName();
  a.click();
}

/** The page frame. The title is the name of the app, and a page with no app yet is "Studio IDE". */
function Frame({ children, title, subtitle, actions, rail }: {
  children: React.ReactNode; title?: string; subtitle?: string; actions?: React.ReactNode;
  rail?: { open: boolean; onToggle: () => void; noun: string };
}) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <AppTopBar title={title?.trim() || "Studio IDE"} subtitle={subtitle} icon="Boxes"
        back={{ href: "/studio", label: "Back to Studio" }} rail={rail} actions={actions} />
      {children}
      {ONE_IDE ? <NoIdeTabs /> : null}
    </div>
  );
}

/** STU-CF-R2: this frame is not the one IDE, so App and Files of the phone bar have nothing to do. */
function NoIdeTabs() {
  usePhoneBar({ hide: [PHONE_APP_EVENT, PHONE_FILES_EVENT] });
  return null;
}

function Off() {
  const router = useRouter();
  return (
    <Frame>
      <EmptyState icon="Inbox" message="This app is not available to you."
        hint="AI Studio may be off for your workspace, or the app is not yours. Go back to Studio and open one of your apps."
        action={{ label: "Back to Studio", icon: "ArrowLeft", onClick: () => router.push("/studio") }} />
    </Frame>
  );
}

function Ide({ pkg }: { pkg: string }) {
  const router = useRouter();
  // STU-LAND (task 5554): the fact of the server for this org. Off, the IDE stores no check of its own, as on main.
  const codeFirst = useStudioCodeFirstOn();
  // The same delete as the app page. A deleted app returns to the library.
  const remove = usePackageDelete(pkg, () => router.replace("/studio"));
  // STU-MCP S3c: the backups of the data. The entry shows only when the server gives the list.
  const backups = useDataBackups(pkg);
  const [backupsOpen, setBackupsOpen] = useState(false);
  /** The prepared version that the Publish box shows (S3d). Read at the press, and undefined while that read runs, so the draft never shows first. */
  const [prepared, setPrepared] = useState<string | null | undefined>(null);
  const publishSeq = useRef(0);
  const openPublish = () => {
    setPublishProblems([]);
    setPrepared(undefined);
    setPublishOpen(true);
    // The newest press wins, so an older read never swaps the box.
    const mine = ++publishSeq.current;
    void backups.fresh().then((id) => { if (mine === publishSeq.current) setPrepared(id); });
  };
  const backupItems = backups.shown ? [{ label: "Backups", icon: "DatabaseBackup", onSelect: () => setBackupsOpen(true) }] : [];
  const params = useSearchParams();
  const { isMobile } = useViewMode();
  const rawWatch = useDraftWatch(pkg);
  const change = useLandedChange(pkg, rawWatch);
  // The member's own save marks its hash first, so the change bar says "You saved" and not "Mira or another tab".
  const { markOwn } = change;
  const watch = useMemo(() => ({ ...rawWatch, adopt: (next: PackageDraft) => { markOwn("you", next.manifestHash); rawWatch.adopt(next); } }), [rawWatch, markOwn]);
  const { draft } = watch;
  const [publishOpen, setPublishOpen] = useState(false);
  // STU-CF-R2: a restore reads the version count again.
  const [restores, setRestores] = useState(0);
  const [publishProblems, setPublishProblems] = useState<Problem[]>([]);
  const [pendingText, setPendingText] = useState(0);
  const editor = useDraftEditor(pkg, watch, pendingText);
  const files = useDraftFiles(pkg, FILES_ON);
  const [tabPick, setTab] = useState<string>("preview");
  // ONE-1a: the open tabs of the one IDE. A file tab leaves with its file, and all leave with the branch.
  const [ideTabsPick, setIdeTabs] = useState(initialTabs);
  const filePaths = useMemo(() => sortedPaths(files.files), [files.files]);
  // ONE-4: a form tab leaves with its part. The working copy names the parts, so a delete in a form closes its tab.
  const formKeys = useMemo(() => partKeys(editor.shown), [editor.shown]);
  const ideTabs = keepForms(files.branch ? keepFiles(ideTabsPick, filePaths) : dropFiles(ideTabsPick), formKeys);
  const ideFile = tabFile(ideTabs.active);
  const ideForm = tabForm(ideTabs.active);
  // ONE-1a: the tabs follow the file actions of the Files tab (add, rename, delete), in this render.
  const picked = files.state.selected;
  const [seenPick, setSeenPick] = useState(picked);
  if (ONE_IDE && picked !== seenPick) {
    setSeenPick(picked);
    setIdeTabs((s) => followSelected(s, seenPick, picked, filePaths));
  }
  // STU-CF-R2: the one IDE on this screen. A phone needs the shell sheet for Mira, so with the shell chat
  // off a phone gets the page as before.
  const onePhone = ONE_IDE && isMobile && shellChatOn();
  const one = onePhone || (ONE_IDE && !isMobile);
  // The tab of the Files branch leaves with the branch (a cleared draft of a member with no code right).
  const tab = one ? (ideForm !== null ? "form" : ideTabs.active === JSON_TAB ? "code" : ideFile !== null || ideTabs.active === FILES_VIEW ? "files" : "preview") : tabPick === "files" && !files.branch ? "preview" : tabPick;
  const reportPending = useCallback((d: 1 | -1) => setPendingText((n) => Math.max(0, n + d)), []);
  const [phoneTab, setPhoneTab] = useState<string>("editor");
  // STU-CF-R2: the phone view of the one IDE, App or Files. Mira is the shell's sheet.
  const [phoneView, setPhoneView] = useState<PhoneView>("app");
  // STU-CHAT D6 (task 5842): "Open in editor" on a diff of the build chat opens the file here, as a pick
  // of a file in the tree does (`pick` below): its tab in the one IDE, and on a phone the App view, which
  // holds the tabs. The Files view holds only the tree.
  useIdeFileOpener(rawWatch.draft && !rawWatch.off ? pkg : null, (path) => {
    files.select(path);
    if (one) {
      setIdeTabs((s) => openFile(s, path));
      if (isMobile) setPhoneView("app");
      return;
    }
    setTab("files");
    if (isMobile) setPhoneTab("editor");
  });
  const [explorerOpen, setExplorerOpen] = useState(true);
  // ONE-1a: the fold of the member, read from the browser until the member presses the key or the rail.
  const [filesPick, setFilesPick] = useState<boolean | null>(null);
  const filesOpen = filesPick ?? (ONE_IDE ? readFilesOpen() : true);
  const toggleFiles = () => { const next = !filesOpen; setFilesPick(next); writeFilesOpen(next); };
  useIdeFoldKey(ONE_IDE && !isMobile, toggleFiles);
  const foldKey = useFoldKeyLabel();
  // ONE-1a: the panel waits behind its one line until the member opens it.
  const [problemsOpen, setProblemsOpen] = useState(!ONE_IDE);
  const [phoneProblemsOpen, setPhoneProblemsOpen] = useState(true);
  const [reveal, setReveal] = useState<(Reveal & { seq: number }) | null>(null);
  const object = params.get("object");
  // The page of the Pages tab that the Explorer put in focus. Local state, not the URL.
  const [focusPage, setFocusPage] = useState<string | null>(null);

  // The editor gets the width: the app nav folds while the IDE is open, and opens again on leave.
  // The ref holds the latest fold, so the cleanup reads the state of that moment.
  const fold = useOptionalSidebarFold();
  const foldRef = useRef(fold);
  useEffect(() => { foldRef.current = fold; });
  const leaveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    // A strict-mode remount runs the cleanup and the effect at once. The give-back waits one tick, and
    // the effect cancels it, so only a real leave gives the nav back.
    if (leaveTimer.current) { clearTimeout(leaveTimer.current); leaveTimer.current = null; }
    const f = foldRef.current;
    if (!f) return;
    // A fold that the IDE made before a reload stays marked. A new fold needs the auto fold on.
    if (foldOnOpen({ collapsed: f.collapsed, enabled: autoFoldEnabled() })) {
      f.foldForWork();
      markFolded();
    }
    return () => {
      leaveTimer.current = setTimeout(() => {
        leaveTimer.current = null;
        const now = foldRef.current;
        const st = assistantState();
        const dockHolds = st.open && st.mode === "dock" && dockFoldsNav(window.innerWidth, false);
        if (now && restoreOnLeave({ marked: foldMarked(), collapsed: now.collapsed, dockHolds })) now.toggle();
        clearFoldMark();
      }, 0);
    };
  }, []);

  // The dock opens on the right once, when the app is on screen. A member who closes it keeps it closed.
  useEffect(() => {
    // Below the dock floor the dock would float over the page, so the shell's strip and sheet serve a phone.
    if (window.innerWidth >= DOCK_MIN_VIEWPORT && !assistantState().open) openAssistant();
  }, []);

  // The tabs, the Explorer and the Problems draw what the member edits. The facts below keep the STORED draft.
  const manifest = editor.shown;
  const hash = useMemo(() => draftHash(manifest), [manifest]);
  const outline = useMemo(
    () => buildOutline(manifest, { frame: APP_FRAME, files: files.branch ? { paths: filePaths } : null }),
    [manifest, files.branch, filePaths],
  );
  const { server } = editor.state;
  // REL-R4a: the stored draft and the stored objects tell the check which old relation targets the app
  // holds. The objects are the synced live version, so a field that the draft dropped can come back.
  const stored = useMemo(() => [draft?.manifest, { objects: draft?.objects ?? [] }], [draft]);
  const checked = useMemo(() => [...server, ...checkDraft(manifest, stored)], [server, manifest, stored]);
  // A refusal of a publish is shown in the panel too, but it never blocks the next try.
  const problems = useMemo(() => [...checked, ...publishProblems], [checked, publishProblems]);
  // A refusal of the server check lands in the Problems panel at its path, so the panel opens for it.
  const [seenServer, setSeenServer] = useState(server);
  if (server !== seenServer) {
    setSeenServer(server);
    if (server.length > 0) { setProblemsOpen(true); setPhoneProblemsOpen(true); }
  }
  const liveRows = useMemo(() => (draft?.objects ?? []) as unknown as LiveObject[], [draft]);
  // I8a: the connections of the STORED draft. A 404 (the gate off) gives no line. A new stored hash
  // (a save, Mira's save, an undo) reads them again, and a focus does too, so the return reads "met".
  const conns = useCachedResource<ConnectionRow[]>(connectionsKey(pkg), () => getConnections(pkg), { revalidateOnFocus: true });
  const storedHash = draft?.manifestHash ?? null;
  const seenHash = useRef(storedHash);
  const refreshConns = conns.refresh;
  useEffect(() => {
    if (seenHash.current === storedHash) return;
    seenHash.current = storedHash;
    refreshConns();
  }, [storedHash, refreshConns]);
  // A failed read (a 5xx, the network) shows its own line with Retry, never an empty panel.
  const panel = useMemo(() => connectPanel(conns.data, conns.error, pkg), [conns.data, conns.error, pkg]);
  const retrying = conns.loading || conns.refreshing;
  // No facts when the app is gone (404): Mira must never save to a deleted app.
  // STU-CF-R2: the dock is for THIS app while the page is open ("Building · name"), and it gives the
  // regular chat back when the page leaves. It comes BEFORE the facts and the held brief: a held brief
  // that asks for a fresh chat then makes the build thread, and no second one.
  // It starts at once, before the draft loads, so the dock never shows the regular chat first.
  // STU-LAND (task 5554): the build mode of the dock is part of the one IDE, so it waits for
  // `NEXT_PUBLIC_STUDIO_ONE_IDE`. Off, the dock stays the regular chat, as before STU-CF-R2.
  useAssistantBuild(ONE_IDE && !watch.off ? { pkg, name: !draft ? "" : cleanAppName(draft.name, draft.manifest) } : null);
  useAssistantFacts(
    draft && !watch.off ? ideFacts({ id: draft.id, name: draft.name }, draft.manifest, draft.manifestHash) : null,
  );
  // "Build it" held a brief for this package. The facts above are published by the effect of the same
  // commit, which runs before this one, so the ask now names THIS package and makes no second one.
  const draftId = draft && !watch.off ? draft.id : null;
  useEffect(() => {
    if (!draftId) return;
    const sent = sendHeldBrief({
      pkg,
      facts: currentAssistantFacts(),
      send: (text) => openAssistant({ text, fresh: true }),
    });
    // STU-CF-R2: a phone opens on the App tab. "Build it" is the one case that raises Mira's sheet.
    if (sent && onePhone) openAssistant({ mode: "full" });
  }, [draftId, pkg, onePhone]);

  if (watch.off) return <Off />;
  if (!draft) {
    return (
      <Frame>
        <div className="p-4">
          {watch.stale && !watch.loading ? (
            <p role="alert" className="text-sm text-destructive">{watch.stale}</p>
          ) : (
            <RecordsStatus loading error={null} onRetry={watch.refresh} />
          )}
        </div>
      </Frame>
    );
  }

  const setObject = (name: string) => router.replace(buildHref(pkg, name));
  const pick = (p: { object: string | null; tab: OutlineTab | null; reveal?: Reveal; page?: string; file?: string; part?: FormPart }) => {
    if (one) {
      // A file opens its tab. "Add file" opens the Files tab, so a draft with no files gets its first one.
      // ONE-4: an object, a view or a declared page opens its form tab. app.json, an action, a workflow and
      // the skill open the JSON. Each other part shows in the App.
      if (p.file) { files.select(p.file); setIdeTabs((s) => openFile(s, p.file as string)); }
      else if (p.tab === "files") { files.select(null); setIdeTabs(openFilesView); }
      else if (p.part) { const part = p.part; setIdeTabs((s) => openForm(s, part)); }
      else if (p.tab === "code") { setIdeTabs(openJson); if (p.reveal) setReveal({ ...p.reveal, seq: (reveal?.seq ?? 0) + 1 }); }
      else { if (p.object) setObject(p.object); setIdeTabs((s) => showTab(s, APP_TAB)); }
      if (isMobile) setPhoneView("app");
      return;
    }
    if (p.file) files.select(p.file);
    if (p.object) setObject(p.object);
    if (p.page) setFocusPage(p.page);
    if (p.tab) setTab(p.tab);
    if (p.reveal) setReveal({ ...p.reveal, seq: (reveal?.seq ?? 0) + 1 });
    if (isMobile) setPhoneTab("editor");
  };
  const live = draft.liveVersion !== null;
  const filesSeen = filesSeenFor(FILES_ON, files.state.load, files.state.loaded);
  const block = publishBlock({
    dirty: editor.dirty || files.dirty, saving: editor.state.saving || files.state.saving, undoing: change.undoing, fault: editor.state.fault !== null,
    errors: checked.filter((x) => x.severity === "error").length, hash: draft.manifestHash,
    filesUnknown: !filesSeen.known,
  });
  const actions = (
    <>
      <Badge tone={live ? "success" : "warning"} size="xs">{live ? `Live v${draft.liveVersion}` : "Draft"}</Badge>
      <Button variant="primary" size={isMobile ? "icon" : "sm"} icon="Rocket" disabled={block !== null}
        aria-label={block ? `Publish. ${block}` : "Publish"} title={block ?? "Publish the saved draft"}
        onClick={openPublish}>
        {isMobile ? null : "Publish"}
      </Button>
      <Button variant="secondary" size="sm" icon="ExternalLink" href={previewHref(pkg, object ?? undefined)}>
        Open app
      </Button>
      {/* ONE-6: the outside kit, for a coding agent such as Claude Code. */}
      <Button variant="ghost" size={isMobile ? "icon" : "sm"} icon="Download" href={OUTSIDE_KIT_HREF}
        download={outsideKitFileName()} aria-label={OUTSIDE_KIT_LABEL} title={OUTSIDE_KIT_TITLE}>
        {isMobile ? null : OUTSIDE_KIT_LABEL}
      </Button>
      <CardMenu name={draft.name} busy={remove.reading} items={[
        ...backupItems,
        { label: "Delete app", icon: "Trash2", onSelect: () => void remove.ask(), danger: true },
      ]} />
    </>
  );

  const onRestored = (next: PackageDraft) => {
    applyRestored(next, { adopt: watch.adopt, reloadEditor: editor.reload, reloadFiles: files.reload });
    setRestores((n) => n + 1);
  };
  // The page as before. With the one IDE flag on it is the phone with no shell chat, so the versions stay here.
  const explorer = (
    <>
      <Explorer outline={outline} selectedObject={object} selectedFile={files.state.selected} onPick={pick} fullNames={ONE_IDE} />
      {ONE_IDE ? <RevisionsPanel pkg={pkg} draft={draft} filesBasedOn={filesBasedOnFor(files.state.loaded)} dirty={editor.dirty || files.dirty}
        onRestored={onRestored} /> : null}
    </>
  );
  // STU-CF-R2: the versions of the History sheet of the one IDE.
  const versions = one ? <RevisionsPanel pkg={pkg} draft={draft} filesBasedOn={filesBasedOnFor(files.state.loaded)} dirty={editor.dirty || files.dirty}
    onRestored={onRestored} bare undoStep offLine={versionsOffLine(change.landed !== null)} /> : null;
  const stale = (
    <>
      {watch.stale ? <p role="status" className="border-b border-border px-3 py-1 text-xs text-muted-foreground">{watch.stale}</p> : null}
      {remove.readProblem ? <p role="alert" className="border-b border-border px-3 py-1 text-xs text-destructive">{remove.readProblem}</p> : null}
    </>
  );
  const locked = editor.locked || change.undoing;
  // ONE-4: the form part whose code text the editor holds as a fault. Its Code side shows the fault line,
  // so the page line stays off there, and names the part everywhere else.
  const heldKey = editor.state.fault !== null ? heldPart(editor.state) : null;
  const heldForm = heldKey !== null ? partOfKey(heldKey) : null;
  const formHeldHere = ideForm !== null && heldKey === partKey(ideForm) && formSide(ideTabs, ideForm) === "code";
  const lockedLine = editor.state.fault !== null && tab !== "code" && tab !== "files" && !formHeldHere ? (
    <p role="status" className="border-b border-border px-3 py-1 text-xs text-warning">
      {heldForm
        ? `The code of ${heldForm.name} holds a text that the draft cannot take. Fix it there, or press Revert, before you edit here.`
        : `${one ? "app.json" : "The Code tab"} holds JSON that does not parse. Fix it there, or press Revert, before you edit here.`}
    </p>
  ) : null;
  const body = (
    <PendingTextContext.Provider value={reportPending}>
    <div className="min-h-0 flex-1 overflow-y-auto">
      {tab === "preview" && !one ? <PreviewTab manifest={manifest} hash={hash} pkg={pkg} object={object} onObject={setObject} live={!!draft && !editor.dirty} /> : null}
      {tab === "data" ? <DataTab manifest={manifest} object={object} onObject={setObject} onChange={editor.edit} live={liveRows} liveEdits={draft?.liveEdits} locked={locked} /> : null}
      {tab === "views" ? <ViewsTab manifest={manifest} onChange={editor.edit} locked={locked} /> : null}
      {APP_FRAME && tab === "pages" ? <PagesTab manifest={manifest} onChange={editor.edit} locked={locked} focusPage={focusPage} /> : null}
      {tab === "form" && ideForm ? (
        <FileFormTab part={ideForm} side={formSide(ideTabs, ideForm)} onSide={(side) => setIdeTabs((s) => setFormSide(s, ideForm, side))}
          manifest={manifest} onChange={editor.edit} onCode={editor.typeCode} onSave={editor.save} locked={locked}
          onHold={(text, fault) => editor.hold(partKey(ideForm), text, fault)}
          held={heldKey === partKey(ideForm) && editor.state.fault && editor.state.code !== null ? { text: editor.state.code, fault: editor.state.fault } : null}
          otherHeld={editor.state.fault !== null && heldKey !== partKey(ideForm)}
          saving={editor.state.saving || change.undoing} live={liveRows} liveEdits={draft?.liveEdits}
          onObject={(name) => setIdeTabs((s) => openForm(s, { kind: "object", name }))} />
      ) : null}
      {tab === "files" && files.branch ? <FilesTab draft={files} languageOf={ONE_IDE ? monacoLanguage : undefined} compact={one} /> : null}
      {tab === "code" ? <CodeTab manifest={manifest} text={editor.codeText} editorKey={editor.codeKey} readOnly={editor.state.saving || change.undoing} fault={editor.state.fault} reveal={reveal}
        onText={editor.typeCode} onSave={editor.save} /> : null}
    </div>
    </PendingTextContext.Provider>
  );
  const changeBar = (scrolls: boolean) => (
    <ChangeBar landed={change.landed} dirty={editor.dirty} saving={editor.state.saving} fault={editor.state.fault !== null}
      undoing={change.undoing} note={change.note} liveBlock={change.liveBlock} scrolls={scrolls} onUndo={change.undo} onReload={editor.reload} />
  );
  const editBar = (
    <EditBar state={editor.state} dirty={editor.dirty} newer={editor.newer} onSave={editor.save} onRevert={editor.revert} onReload={editor.reload} hideJson={tab === "code"}
      changes={editor.changes} editText={editor.editText} />
  );
  const editorPane = (
    <>
      {changeBar(true)}
      <Tabs tabs={files.branch ? [...TABS.slice(0, -1), FILES_TAB, ...TABS.slice(-1)] : TABS} activeTab={tab} onTabChange={setTab} variant="underline" chrome="inline" className="px-2 pt-1" />
      {tab === "files" ? null : editBar}
      {stale}
      {lockedLine}
      {body}
    </>
  );

  // STU-CF-R2: the author check of the draft screens. It draws nothing that the member sees. It compiles each
  // saved screen, runs it, and PUTs the result to `/files/check`, so Mira gets an answer with no click.
  // STU-LAND (task 5554): only for an org on STUDIO_CODE_FIRST_ORGS. Off, no hidden check runs, as on main.
  const checker = CODE_SCREENS_ON && codeFirst ? <DraftScreenChecker pkg={pkg} /> : null;
  // A restore changes the draft, the files, the live version and the records.
  const onBackupBack = () => {
    editor.reload();
    if (FILES_ON) files.reload();
    invalidate(`studio:package-preview:pkg:${pkg}`);
    invalidate(`studio:${pkg}:live:`);
    watch.refresh();
    setRestores((n) => n + 1);
  };
  const backupsSheet = (
    <BackupsSheet open={backupsOpen} phone={isMobile} onClose={() => setBackupsOpen(false)} pkg={pkg} dirty={editor.dirty || files.dirty}
      list={backups.list} load={backups.load} onRestored={onBackupBack} />
  );
  const dialog = (
    <PublishDialog open={publishOpen} pkg={pkg} name={draft.name} manifest={draft.manifest} hash={draft.manifestHash} files={filesSeen}
      liveVersion={draft.liveVersion} onClose={() => setPublishOpen(false)} onPublished={() => { invalidate(`studio:${pkg}:live:`); watch.refresh(); void backups.load(); }}
      onPrepared={() => { void backups.load(); }} preparedBackup={prepared}
      onProblems={(ps) => { setPublishProblems(ps); setProblemsOpen(true); setPhoneProblemsOpen(true); }}
      onReload={() => { editor.reload(); if (FILES_ON) files.reload(); }} />
  );

  // The problems, the missing connections and a failed read of the connections, as one count.
  const problemCount = (phoneProblemsCount(problems.length, conns.data) ?? 0) + (panel.failure ? 1 : 0);

  const problemsPanel = (
    <ProblemsPanel problems={problems} open={phoneProblemsOpen} onToggle={() => setPhoneProblemsOpen((o) => !o)} fill
      connections={panel.lines} missing={panel.missing} failure={panel.failure} onRetry={refreshConns} retrying={retrying} />
  );

  if (one) {
    // The edit bar shows on a form and on app.json. On the App it shows only with something to do.
    const bars = (
      <>
        {tab === "files" || (tab === "preview" && !editor.dirty && !editor.newer && !editor.state.notice) ? null : editBar}
        {stale}
        {lockedLine}
      </>
    );
    return (
      <OneShell pkg={pkg} draft={draft} manifest={manifest} hash={hash} live={!editor.dirty} frame={APP_FRAME} filesOn={FILES_ON} restores={restores}
        object={object} onObject={setObject} files={files} tabs={ideTabs}
        onTab={(id) => { const f = tabFile(id); if (f !== null || id === FILES_VIEW) files.select(f); setIdeTabs((s) => showTab(s, id)); }}
        onCloseTab={(id) => setIdeTabs((s) => closeTab(s, id))} onPick={pick}
        onAddFile={() => pick({ object: null, tab: "files" })} editor={body} bars={bars}
        panel={{ problems: problems.filter((x) => !isEmptyHint(x)), connections: panel.lines, missing: panel.missing, failure: panel.failure, onRetry: refreshConns, retrying }}
        problemCount={problemCount - problems.filter(isEmptyHint).length} problemsOpen={problemsOpen} onProblemsOpen={setProblemsOpen}
        change={changeBar(false)} changed={change.landed !== null} versions={versions}
        publishBlock={block} onPublish={openPublish}
        onRun={() => { void files.refresh(); watch.refresh(); setIdeTabs((s) => showTab(s, APP_TAB)); }}
        onAppView={() => {
          const qs = switchedQuery(params.toString());
          if (qs !== params.toString()) router.replace(`/studio/build?${qs}`, { scroll: false });
        }}
        onLogoChanged={watch.refresh}
        menu={[
          // A menu item is no link, so the leave guard cannot see it: the page asks first.
          // STU-RUN-2: the page of an app draws the published version, so the item says so. With none, it draws the draft.
          { label: live ? OPEN_LIVE_APP : "Open app", icon: "ExternalLink", onSelect: () => { if (mayLeave(editor.dirty || files.dirty)) router.push(previewHref(pkg, object ?? undefined)); } },
          { label: OUTSIDE_KIT_LABEL, icon: "Download", onSelect: saveOutsideKit },
          ...backupItems,
          { label: "Delete app", icon: "Trash2", onSelect: () => void remove.ask(), danger: true },
        ]}
        menuBusy={remove.reading}
        rail={{ open: filesOpen, onToggle: toggleFiles, noun: `the files (${foldKey})` }}
        phone={onePhone} view={phoneView} onView={setPhoneView}
        dialogs={<>{dialog}{remove.dialog}{backupsSheet}{checker}</>} />
    );
  }

  if (isMobile) {
    // The Problems tab counts each problem and each missing connection, so a phone shows them before a tap.
    const count = phoneProblemsCount(problems.length, conns.data);
    const phoneTabs = PHONE_TABS.map((t) => (t.id === "problems" && count !== undefined ? { ...t, count } : t));
    return (
      <Frame title={draft.name} actions={actions}>
        <Tabs tabs={phoneTabs} activeTab={phoneTab} onTabChange={setPhoneTab} variant="segmented" chrome="inline" className="p-2" />
        <div className="flex min-h-0 flex-1 flex-col">
          {phoneTab === "explorer" ? <div className="min-h-0 flex-1 overflow-y-auto">{explorer}</div> : null}
          {phoneTab === "editor" ? editorPane : null}
          {phoneTab === "problems" ? problemsPanel : null}
        </div>
        {dialog}
        {checker}
        {remove.dialog}
        {backupsSheet}
      </Frame>
    );
  }

  return (
    <Frame title={draft.name} actions={actions}
      rail={{ open: explorerOpen, onToggle: () => setExplorerOpen((o) => !o), noun: "the explorer" }}>
      <div className="flex min-h-0 min-w-0 flex-1">
        {explorerOpen ? (
          <aside aria-label="Explorer" className="w-60 shrink-0 overflow-y-auto border-r border-border bg-card/40">
            {explorer}
          </aside>
        ) : null}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {editorPane}
          <ProblemsPanel problems={problems} open={problemsOpen} onToggle={() => setProblemsOpen((o) => !o)}
            connections={panel.lines} missing={panel.missing} failure={panel.failure} onRetry={refreshConns} retrying={retrying} />
        </div>
      </div>
      {dialog}
      {checker}
      {remove.dialog}
      {backupsSheet}
    </Frame>
  );
}

function BuildBody() {
  const pkg = useSearchParams().get("pkg");
  if (!pkg) {
    return (
      <Frame>
        <EmptyState icon="PackageOpen" message="No app is open in the IDE."
          hint="Go back to Studio, then press Build it or open an app." />
      </Frame>
    );
  }
  return <Ide key={pkg} pkg={pkg} />;
}

export default function StudioBuildPage() {
  return (
    <Suspense fallback={null}>
      <BuildBody />
    </Suspense>
  );
}
