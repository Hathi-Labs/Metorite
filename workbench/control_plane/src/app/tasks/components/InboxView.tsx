"use client";

import Button from "@/components/ui/Button";
import AppIcon, { themedIcon, type ThemedIcon } from "@/components/Icon";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  KeyboardEvent,
} from "react";
import { useRouter } from "next/navigation";
import FilterPills from "@/components/FilterPills";
import { EmptyState } from "@/components/EmptyState";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { clampCursor, stepCursor } from "@/lib/cursor";
import {
  NO_SELECTION,
  type SelectionState,
  clickSelect,
} from "@/lib/selection";
import { useTaskStore } from "../lib/taskStore";
import { Disposition, MyTask } from "../lib/types";
import {
  DateBucketKey,
  dateBucket,
  isTickled,
  resurfacesAt,
  matchWhere,
  msSince,
  relativeTime,
} from "../lib/utils";
import {
  type InboxScope,
  inboxKind,
  inboxRows,
  orderInbox,
} from "../lib/inbox";
import {
  type CaptureDestination,
  openHashQuery,
  stripOpenHash,
  submitCaptureBox,
} from "../lib/quickAdd";
import { captureDestinations, destinations, useCompanyTree } from "../lib/companyTree";
import { inboxEmptyCopy } from "../lib/emptyState";
import { DELETE_LABEL, MIXED_LABEL, REMOVE_LABEL } from "../lib/removal";
import { InboxCard } from "./InboxCard";
import { InboxTable } from "./InboxTable";
import { AttachmentComposer } from "./AttachmentComposer";
import type { TaskAttachment } from "../lib/types";
import { ClarifyModal } from "./ClarifyModal";
import { CaptureLine } from "./CaptureLine";
import { CaptureRows } from "./CaptureRows";
import { CaptureProjectChip } from "./CaptureProjectChip";
import { useCaptureLine, usePlainFlow } from "../lib/useCaptureLine";
import { readSortMode, saveSortMode, subscribeSortMode } from "../lib/sortCard";
import { SortCards } from "./SortCard";
import { filterWord, shellBarOn } from "@/lib/shell/registry";
import { TASK_WORDS, VIEW_TITLES } from "../lib/viewTitles";

/** My tasks in the Projects app. */
const MY_TASKS_HREF = "/projects?app=my-tasks";
const AGING_MS = 3 * 24 * 3600 * 1000; // GTD: empty regularly — flag stale items

/** The inbox's selection is its own (its bulk actions are GTD dispositions,
 *  not archive/delete), but the GRAMMAR is the shared one — see `toggleSelect`. */
const NOBODY: ReadonlySet<string> = new Set();

// Density preference (cards vs Notion-style dense list), sticky per browser.
// Read via useSyncExternalStore so SSR HTML (always "cards") hydrates cleanly
// and the client value takes over without a mismatch.
const DENSITY_KEY = "cc.tasks.inboxDensity";
const densityListeners = new Set<() => void>();
function subscribeDensity(cb: () => void) {
  densityListeners.add(cb);
  const onStorage = (e: StorageEvent) => {
    if (e.key === DENSITY_KEY) cb();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    densityListeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
}
function readDensity(): "cards" | "list" {
  try {
    return window.localStorage.getItem(DENSITY_KEY) === "list" ? "list" : "cards";
  } catch {
    return "cards";
  }
}

type DateFilter = "all" | DateBucketKey;
type SortOrder = "newest" | "oldest";

/**
 * The Inbox (my_tasks_cutover.md §5 S6g — one inbox).
 *
 * ONE list of what I captured (D170, INB-1, 2026-11-03). Work a colleague
 * assigned to me is in My tasks as New, not here. `inbox.ts` is the rule for
 * what the list holds, and the sidebar badge reads the same rule, so the
 * header's "N to process" equals the badge. Search, the date pills,
 * selection, the keyboard and "Clarify next" all walk this one list.
 *
 * ⚠️ The Inbox is NEVER scoped by an Area (S6b repair, 2026-09-23). A capture
 * lands in the personal ROOT, before any Area, so an Area scope would empty
 * this list. Clarify is where a capture gets its Area.
 */
export function InboxView({ embedded = false }: { embedded?: boolean } = {}) {
  const items = useTaskStore((s) => s.items);
  const loading = useTaskStore((s) => s.loading);
  const backend = useTaskStore((s) => s.backend);
  const captureLine = useTaskStore((s) => s.captureLine);
  const openPromote = useTaskStore((s) => s.openPromote);
  const promote = useTaskStore((s) => s.promoteDialog);
  const openClarify = useTaskStore((s) => s.openClarify);
  const openQuickCapture = useTaskStore((s) => s.openQuickCapture);
  const lastCaptureIds = useTaskStore((s) => s.lastCaptureIds);
  const undoLastCapture = useTaskStore((s) => s.undoLastCapture);
  const bulkDispose = useTaskStore((s) => s.bulkDispose);
  const requestDelete = useTaskStore((s) => s.requestDelete);
  const undeferItem = useTaskStore((s) => s.undeferItem);
  const dupNotice = useTaskStore((s) => s.dupNotice);
  const resolveDupNotice = useTaskStore((s) => s.resolveDupNotice);
  const processed = useTaskStore((s) => s.processedThisSession);
  const clarifyModalOpen = useTaskStore((s) => s.clarifyModalOpen);
  const quickCaptureOpen = useTaskStore((s) => s.quickCaptureOpen);
  const personalRootId = useTaskStore((s) => s.personalRootId);
  const areas = useTaskStore((s) => s.areas);
  const projects = useTaskStore((s) => s.projects);
  const createArea = useTaskStore((s) => s.createArea);
  const selectView = useTaskStore((s) => s.selectView);
  const router = useRouter();

  // ── what the Inbox holds, and which kind each row is (`inbox.ts`) ──
  const areaIds = useMemo(() => areas.map((a) => a.id), [areas]);
  const scope: InboxScope = useMemo(
    () => ({ personalRootId, areaIds }),
    [personalRootId, areaIds],
  );
  const kindOf = useCallback((i: MyTask) => inboxKind(i, scope), [scope]);
  // PF-3 — a task that waits to be filed is on its way out, so it does not show
  // here in the seconds of its Undo. An Undo or a failure shows it again.
  const pending = useTaskStore((s) => s.pendingPromote);
  const sending = useTaskStore((s) => s.sendingIds);
  const filing = pending?.filing ? pending : null;
  const allRows = useMemo(
    () => inboxRows(items).filter((i) => !sending.has(i.id) && !(filing?.ids ?? [filing?.id]).includes(i.id)),
    [items, filing, sending],
  );
  const activeInbox = allRows;
  // Tickler = deferred captures.
  const tickler = useMemo(
    () =>
      items
        .filter(
          (i) =>
            !i.archivedAt &&
            i.disposition === "INBOX" &&
            isTickled(i),
        )
        .sort((a, b) => (resurfacesAt(a) ?? "").localeCompare(resurfacesAt(b) ?? "")),
    [items],
  );

  const oldest = useMemo(() => {
    if (!activeInbox.length) return null;
    return activeInbox.reduce((a, b) =>
      new Date(a.createdAt) < new Date(b.createdAt) ? a : b,
    );
  }, [activeInbox]);
  const isAging = !!oldest && msSince(oldest.createdAt) > AGING_MS;

  const undoCount = useMemo(
    () => lastCaptureIds.filter((id) => allRows.some((i) => i.id === id)).length,
    [lastCaptureIds, allRows],
  );

  // ── the company tree, for the capture chip and `#` (`companyTree.ts`) ──
  const { roots } = useCompanyTree(backend === "live");
  const tree = useMemo(() => destinations(roots), [roots]);
  const captureTargets = useMemo(
    () => captureDestinations({ areas, tree, projects }),
    [areas, tree, projects],
  );

  // PF-4 — one card at a time, or the list. The switch shows with the flag on.
  const plain = usePlainFlow(allRows.length ? allRows[0].title : null);
  const sortMode = useSyncExternalStore(subscribeSortMode, readSortMode, () => "card");
  const cards = plain === "on" && sortMode === "card";
  // A move from the full panel waits too, and its row is still INBOX.
  const cardRows = useMemo(() => orderInbox(allRows.filter((i) => i.id !== pending?.id), "oldest"), [allRows, pending]);
  /** The one task that "All details" opened. The panel closes after it. */
  const [detailsId, setDetailsId] = useState<string | null>(null);
  const subtaskPrompt = useTaskStore((s) => s.subtaskPrompt);
  const deleting = useTaskStore((s) => s.pendingDeleteIds);

  // ── local UI state ──
  const [value, setValue] = useState("");
  const [captureDest, setCaptureDest] = useState<CaptureDestination | null>(null);
  const [chipOpen, setChipOpen] = useState(false);
  const hashQuery = openHashQuery(value);
  const [search, setSearch] = useState("");
  const [dateFilter, setDateFilter] = useState<DateFilter>("all");
  const [sortOrder, setSortOrder] = useState<SortOrder>("newest");
  const density = useSyncExternalStore(subscribeDensity, readDensity, () => "cards");
  const setDensityPersist = (d: "cards" | "list") => {
    try {
      window.localStorage.setItem(DENSITY_KEY, d);
    } catch { /* private mode */ }
    densityListeners.forEach((cb) => cb());
  };
  const [pendingAtts, setPendingAtts] = useState<TaskAttachment[]>([]);
  const [showTickler, setShowTickler] = useState(false);
  const [cursorId, setCursorId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  // S6g — the ONE promote dialog is the store's (`PromoteHost`), so the card,
  // the table, `m`, this capture box and the mobile sheet open the same one.
  const setPromote = (p: { id: string; destination?: string }) =>
    openPromote(p.id, p.destination);
  // Selection and its shift-anchor as ONE value: they are only meaningful
  // together, and holding them apart meant the keyboard's `x` could write a
  // selection from fresh state and an anchor from stale state.
  const [selection, setSelection] = useState<SelectionState>(NO_SELECTION);
  const selectedIds = selection.selected;
  // Inline editor for the dup-notice "rename existing" affordance: seeded with
  // the new capture's (usually clearer) title.
  const [dupRenaming, setDupRenaming] = useState(false);
  const [dupRenameValue, setDupRenameValue] = useState("");

  const bucketCounts = useMemo(() => {
    const c = { today: 0, yesterday: 0, week: 0, older: 0 };
    for (const i of activeInbox) c[dateBucket(i.createdAt).key]++;
    return c;
  }, [activeInbox]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = activeInbox.filter((i) => {
      if (dateFilter !== "all" && dateBucket(i.createdAt).key !== dateFilter)
        return false;
      if (q && !i.title.toLowerCase().includes(q)) return false;
      return true;
    });
    return orderInbox(filtered, sortOrder);
  }, [activeInbox, search, dateFilter, sortOrder]);

  const pills = [
    // "Any date", not "All": the source pills beside it already say All.
    { id: "all", label: "Any date", count: activeInbox.length },
    { id: "today", label: "Today", count: bucketCounts.today },
    { id: "yesterday", label: "Yesterday", count: bucketCounts.yesterday },
    { id: "week", label: "This week", count: bucketCounts.week },
    { id: "older", label: "Older", count: bucketCounts.older },
  ].filter((p) => p.id === "all" || p.count > 0);

  // WS-27ad — the same transition /projects' board and the rest of /tasks use:
  // a plain pick toggles and becomes the anchor, a shift-pick adds the range
  // between them in the order the list is drawn.
  const toggleSelect = useCallback(
    (id: string, shift = false) =>
      setSelection((prev) =>
        clickSelect(prev, visible.map((i) => i.id), id, shift),
      ),
    [visible],
  );
  const clearSelection = () => setSelection(NO_SELECTION);
  const bulk = (d: Disposition) => {
    bulkDispose([...selectedIds], d);
    clearSelection();
  };
  // ⚠️ S6g. A board row is never deleted from here: the delete path purges
  // when its undo window closes, and on a board task that is the TEAM's task.
  // The board rows in a selection take "Not mine" (TRASH on my overlay).
  //
  // ⚠️ Task 6712. ONE press is ONE act. A second act closes the Undo of the
  // first one, and it purges the rows that the first one soft-deleted. So a
  // mixed selection goes to `requestDelete` whole, and `deleteItems` splits it
  // by the same rule (`canPurge`). Fence: `inboxBulkRemove.test.ts`.
  const selectedRows = visible.filter((i) => selectedIds.has(i.id));
  const selectedBoard = selectedRows.filter((i) => kindOf(i) === "board").map((i) => i.id);
  const selectedMine = selectedRows.filter((i) => kindOf(i) === "personal").map((i) => i.id);
  const bulkRemove = () => {
    if (selectedMine.length) requestDelete([...selectedMine, ...selectedBoard]);
    else if (selectedBoard.length) bulkDispose(selectedBoard, "TRASH");
    clearSelection();
  };
  // One name per act (`removal.ts`): "Delete" for my own task, "Remove from
  // my lists" for a board task. It read "Not mine" here until 2026-09-24.
  const removeLabel = selectedBoard.length
    ? selectedMine.length
      ? MIXED_LABEL
      : REMOVE_LABEL
    : DELETE_LABEL;

  // ── keyboard navigation over the visible list ──
  //
  // WS-27ad — the SHARED cursor (`@/lib/cursor`): arrows move, Enter
  // clarifies, Escape clears. The triage letter keys (`e x t s r 2 m o`)
  // were removed on 2026-10-13 (owner: unnecessary and complicated). Each is
  // a button on the row. Fence: `lib/noLetterKeys.test.ts`.
  //
  // The cursor is held as an ID rather than an index, so it stays on its row
  // when a button on another row changes the list.
  useEffect(() => {
    if (showTickler || cards) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (clarifyModalOpen || quickCaptureOpen || editingId || promote) return;
      const el = e.target as HTMLElement | null;
      if (
        el &&
        (el.tagName === "INPUT" ||
          el.tagName === "TEXTAREA" ||
          el.isContentEditable)
      )
        return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (!visible.length) return;

      const rows = visible.map((i) => i.id);
      const idx = visible.findIndex((i) => i.id === cursorId);

      // Arrows and Enter are the shared cursor's. `stepCursor` returns null for
      // anything it does not own.
      const moved = stepCursor(
        rows,
        { cursor: clampCursor(rows.length, idx), anchor: null, selection: NOBODY },
        e.key,
        false,
      );
      if (moved) {
        e.preventDefault();
        // Enter clarifies rather than "opens" — the inbox's whole job is to
        // process, and `open` is the row the shared cursor was standing on.
        if (moved.open) openClarify(moved.open);
        else setCursorId(rows[moved.cursor] ?? null);
        return;
      }

      // ⚠️ No letter keys (owner, 2026-10-13). Escape stays: it is not a
      // shortcut.
      if (e.key === "Escape") {
        setSelection(NO_SELECTION);
        setCursorId(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    visible,
    cursorId,
    editingId,
    showTickler,
    cards,
    clarifyModalOpen,
    quickCaptureOpen,
    promote,
    openClarify,
  ]);

  // PF-3 — with the line on, it says where the task goes and it files it.
  const boxRef = useRef<HTMLInputElement>(null);
  const goes = useCaptureLine({ text: value, setText: setValue });
  /** PF-3b — the lines of a paste, one row for each. */
  const [pasted, setPasted] = useState<string[] | null>(null);
  const submit = () => {
    goes.dropPaste();
    if (goes.on) {
      if (!value.trim()) return;
      void goes.file({ attachments: pendingAtts.length ? pendingAtts : undefined });
      setValue("");
      setPendingAtts([]);
      return;
    }
    // S6g — the ONE capture-line flow (`captureLine`), and the box's next
    // state from `submitCaptureBox`, which puts the chip back on "Inbox".
    const next = submitCaptureBox(
      { value, dest: captureDest, attachments: pendingAtts, chipOpen },
      captureLine,
      captureTargets,
    );
    setValue(next.value);
    setCaptureDest(next.dest);
    setPendingAtts(next.attachments);
    setChipOpen(next.chipOpen);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape" && chipOpen) {
      e.preventDefault();
      setChipOpen(false);
      return;
    }
    if (goes.onTab(e)) return;
    if (e.key === "Enter") {
      e.preventDefault();
      submit();
    }
  };
  const onCaptureChange = (next: string) => {
    setValue(next);
    if (goes.on) return; // The line opens its own picker for `#`.
    // `#` at the start of a word opens the picker, filtered by what follows.
    if (openHashQuery(next) !== null) setChipOpen(true);
    // Deleting the `#` closes the picker it opened. Left open, the picker
    // would draw its own search box, and that box takes the caret.
    else if (hashQuery !== null) setChipOpen(false);
  };
  const pickDest = (dest: CaptureDestination | null) => {
    setCaptureDest(dest);
    // A pick made while typing `#…` takes the fragment out of the title.
    if (hashQuery !== null) setValue((v) => stripOpenHash(v));
  };
  const startClarify = (id: string) => openClarify(id);

  const selectionActive = selectedIds.size > 0 && !cards;
  const hasRows = allRows.length > 0;

  return (
    <div className="flex h-full flex-col bg-background">
      {/* Mobile heading — the hero is hidden on mobile, so orient the user. */}
      <div className={`flex shrink-0 items-center gap-2 border-b border-border px-4 py-2.5 sm:hidden${embedded ? " hidden" : ""}`}>
        <AppIcon name="Inbox" className="h-4 w-4 shrink-0 text-primary" />
        <h2 className="text-sm font-medium text-foreground">{VIEW_TITLES.inbox}</h2>
        <span className="text-[11px] text-muted-foreground">{TASK_WORDS.captureLine}</span>
      </div>

      {/* Capture header — desktop only (mobile captures via the bottom-nav
          button): title · capture box · attach · mind sweep · shortcuts.
          ⚠️ The row WRAPS, the way Projects' action row does. Below `xl` the
          capture box takes a full-width row of its own under the title and
          the tools. On one row at 768px the box shrank to zero width, because
          the attachments, Mind sweep and the shortcuts button do not shrink.
          `xl` and not `lg`: at a 1024px window the sidebar leaves the pane
          about 780px, and one row there left the text field under 280px.
          Fence: `inboxCaptureRow.test.ts`. */}
      <div className="hidden shrink-0 border-b border-border bg-card sm:block">
        <div className="flex flex-wrap items-center gap-2.5 px-4 py-2.5">
          <div className="flex shrink-0 items-center gap-2">
            <AppIcon name="Inbox" className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-medium text-foreground">{VIEW_TITLES.inbox}</h2>
          </div>
          {/* `overflow-hidden`: the chip's list is portalled (AnchoredPanel),
              so nothing inside needs to spill, and at 768 the chip used to. */}
          <div className="tech-transition order-last flex min-w-0 flex-1 basis-full items-center gap-2 overflow-hidden rounded-lg border border-border bg-background px-3 py-1.5 focus-within:border-primary/50 xl:order-none xl:basis-0">
            <AppIcon name="Plus" className="h-4 w-4 shrink-0 text-muted-foreground" />
            <input
              ref={boxRef}
              value={value}
              onChange={(e) => onCaptureChange(e.target.value)}
              onKeyDown={onKeyDown}
              onPaste={(e) =>
                goes.onPaste(e, (lines) => {
                  setPasted(lines);
                  setValue("");
                })
              }
              readOnly={pasted !== null}
              placeholder="What's on your mind? (# for a project)"
              aria-label="Capture a task"
              className="min-w-0 flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
            />
            {value.trim() ? (
              <Button size="none" radius="keep" layout="inline-flex items-center" type="button" onClick={submit} className="shrink-0 gap-1 rounded-md px-2 py-1 text-xs">
                Add <AppIcon name="CornerDownLeft" className="h-3 w-3" />
              </Button>
            ) : (
              <kbd className="shrink-0 rounded border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground">
                ↵
              </kbd>
            )}
            {/* S6g — where the capture lands. "Inbox" until picked; `#` in
                the box opens the same picker. */}
            {goes.on ? null : (
              <CaptureProjectChip
                value={captureDest}
                onChange={pickDest}
                open={chipOpen}
                onOpenChange={setChipOpen}
                query={hashQuery}
                areas={areas}
                roots={roots}
                projects={projects}
                onCreateArea={createArea}
              />
            )}
          </div>
          {/* Context attachments: photo/file/link kept WITH the capture —
              icon triggers inline; pending chips appear above the icons. */}
          {/* `ml-auto` below `xl` puts the tools at the right end of the
              title row. At `xl` the capture box fills that space instead. */}
          <div className="ml-auto max-w-[320px] shrink-0 xl:ml-0">
            <AttachmentComposer compact attachments={pendingAtts} onChange={setPendingAtts} />
          </div>
          <button
            type="button"
            onClick={() => openQuickCapture("sweep")}
            title={`${TASK_WORDS.addMany}: write one on each line`}
            className="tech-transition inline-flex shrink-0 items-center gap-1.5 rounded-md border border-border px-2 py-1.5 text-xs text-muted-foreground hover:border-primary/40 hover:text-foreground"
            data-capture-btn
          >
            <AppIcon name="Wind" className="h-3.5 w-3.5" />
            <span className="hidden lg:inline">{TASK_WORDS.addMany}</span>
          </button>
        </div>
        {pasted ? (
          <CaptureRows
            lines={pasted}
            className="px-4 pb-3"
            onClose={() => {
              setPasted(null);
              requestAnimationFrame(() => boxRef.current?.focus());
            }}
          />
        ) : goes.show ? (
          <CaptureLine control={goes} onDone={() => boxRef.current?.focus()} className="px-3 pb-2" />
        ) : null}
      </div>

      {/* Capture undo — kept out of the hero so it shows on mobile too */}
      {undoCount > 0 && (
        <div className="shrink-0 border-b border-border bg-secondary/40">
          <div className="flex w-full items-center justify-between px-4 py-2">
            <span className="text-[11px] text-muted-foreground">
              Captured {undoCount} item{undoCount === 1 ? "" : "s"}
            </span>
            <button
              type="button"
              onClick={undoLastCapture}
              className="tech-transition inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
            >
              <AppIcon name="Undo2" className="h-3.5 w-3.5" />
              Undo
            </button>
          </div>
        </div>
      )}

      {/* AI duplicate check on capture (atomizer verdicts): confident
          duplicates were auto-skipped (undoable); "similar" asks the user. */}
      {dupNotice && (
        <div className="shrink-0 border-b border-warning/30 bg-warning/10">
          <div className="flex w-full flex-wrap items-center justify-between gap-2 px-4 py-2">
            <span className="min-w-0 flex-1 text-[11px] text-foreground">
              {dupNotice.verdict === "duplicate" ? (
                <>Already {matchWhere(dupNotice.matchDisposition, dupNotice.matchSource)}: &ldquo;{dupNotice.matchTitle}&rdquo; — not added again.</>
              ) : (
                <>&ldquo;{dupNotice.title}&rdquo; looks similar to {matchWhere(dupNotice.matchDisposition, dupNotice.matchSource)}: &ldquo;{dupNotice.matchTitle}&rdquo;. Same item?</>
              )}
            </span>
            {dupRenaming ? (
              // Rename the EXISTING match to a clearer title (seeded from the
              // new capture). Back-syncs for a SYNCED match; drops the new copy.
              <span className="flex w-full shrink-0 items-center gap-2 sm:w-auto">
                <input
                  value={dupRenameValue}
                  onChange={(e) => setDupRenameValue(e.target.value)}
                  autoFocus
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && dupRenameValue.trim()) {
                      resolveDupNotice("rename", dupRenameValue);
                      setDupRenaming(false);
                    } else if (e.key === "Escape") {
                      setDupRenaming(false);
                    }
                  }}
                  className="min-w-0 flex-1 rounded-md border border-border bg-background/70 px-2 py-1 text-[11px] text-foreground focus:border-primary/50 focus:outline-none sm:w-64"
                />
                <Button size="none" radius="keep" layout="inline-flex items-center" type="button" aria-label="Save name" disabled={!dupRenameValue.trim()} onClick={() => { resolveDupNotice("rename", dupRenameValue); setDupRenaming(false); }} className="gap-1 rounded-md px-2 py-1 text-[11px]">
                  <AppIcon name="Check" className="h-3.5 w-3.5" />
                  Save
                </Button>
                <button
                  type="button"
                  aria-label="Cancel rename"
                  onClick={() => setDupRenaming(false)}
                  className="tech-transition text-muted-foreground hover:text-foreground"
                >
                  <AppIcon name="X" className="h-3.5 w-3.5" />
                </button>
              </span>
            ) : (
              <span className="flex shrink-0 items-center gap-3">
                {dupNotice.verdict === "duplicate" ? (
                  <button
                    type="button"
                    onClick={() => resolveDupNotice("keep")}
                    className="tech-transition text-[11px] font-medium text-primary hover:underline"
                  >
                    Add anyway
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => resolveDupNotice("same")}
                      className="tech-transition text-[11px] font-medium text-primary hover:underline"
                    >
                      Same — remove it
                    </button>
                    <button
                      type="button"
                      onClick={() => resolveDupNotice("keep")}
                      className="tech-transition text-[11px] font-medium text-muted-foreground hover:underline"
                    >
                      Different — keep both
                    </button>
                  </>
                )}
                <Button variant="text" size="none" layout="inline-flex items-center" type="button" onClick={() => { setDupRenameValue(dupNotice.title); setDupRenaming(true); }} className="gap-1 text-[11px]">
                  <AppIcon name="Pencil" className="h-3 w-3" />
                  Rename existing
                </Button>
                <button
                  type="button"
                  aria-label="Dismiss"
                  onClick={() => resolveDupNotice("dismiss")}
                  className="tech-transition text-muted-foreground hover:text-foreground"
                >
                  <AppIcon name="X" className="h-3.5 w-3.5" />
                </button>
              </span>
            )}
          </div>
        </div>
      )}

      {/* Controls — ONE full-width wrap row: count/status chips · filter
          pills · search · sort · density · tickler · Clarify next. (Wraps to
          stacked lines on mobile by itself.) Selection swaps in the bulk bar. */}
      {(hasRows || tickler.length > 0) && (
        <div className="shrink-0 border-b border-border bg-background/80 backdrop-blur">
          {selectionActive && !showTickler ? (
            <div className="flex flex-wrap items-center gap-2 px-4 py-2">
              <span className="text-xs font-medium text-primary">
                {selectedIds.size} selected
              </span>
              <div className="ml-auto flex flex-wrap items-center justify-end gap-1">
                <BulkBtn icon={themedIcon("Lightbulb")} onClick={() => bulk("SOMEDAY")}>
                  {VIEW_TITLES.someday}
                </BulkBtn>
                <BulkBtn icon={themedIcon("FileText")} onClick={() => bulk("REFERENCE")}>
                  {TASK_WORDS.keepAsNote}
                </BulkBtn>
                <BulkBtn icon={themedIcon(selectedMine.length ? "Trash2" : "UserX")} danger onClick={bulkRemove}>
                  {removeLabel}
                </BulkBtn>
                <Button variant="text" size="icon-xs" radius="keep" layout="" type="button" onClick={clearSelection} aria-label="Clear selection" className="rounded-md">
                  <AppIcon name="X" className="h-4 w-4" />
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 px-4 py-2">
              {/* The same number as the sidebar badge (`inboxCount`). */}
              <span className="whitespace-nowrap text-xs font-medium text-muted-foreground">
                {allRows.length} {TASK_WORDS.toSort}
              </span>
              {processed > 0 && (
                <span className="hidden items-center gap-1 whitespace-nowrap text-[11px] text-success sm:inline-flex">
                  <AppIcon name="CheckCircle2" className="h-3 w-3" />
                  {processed} sorted
                </span>
              )}
              {plain === "on" && !showTickler && (
                <span className="inline-flex items-center gap-1" role="group" aria-label="How to sort">
                  <Button type="button" variant="ghost" size="sm" selected={cards} className="max-sm:min-h-11" onClick={() => saveSortMode("card")}>
                    {TASK_WORDS.oneAtATime}
                  </Button>
                  <Button type="button" variant="ghost" size="sm" selected={!cards} className="max-sm:min-h-11" onClick={() => saveSortMode("list")}>
                    {TASK_WORDS.asList}
                  </Button>
                </span>
              )}
              {isAging && oldest && !showTickler && (
                <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-warning/10 px-2 py-0.5 text-[10px] font-medium text-warning">
                  <AppIcon name="AlertCircle" className="h-3 w-3" />
                  oldest {relativeTime(oldest.createdAt)}
                </span>
              )}
              {!showTickler && !cards && (
                <FilterPills
                  items={pills}
                  activeId={dateFilter}
                  onChange={(id) => setDateFilter(id as DateFilter)}
                  className="!min-w-0 max-w-full !shrink !border-0 !px-0 !py-0"
                />
              )}
              {/* Search + view controls: full-width second line on mobile;
                  right-aligned same-line cluster from sm: up. */}
              <div className="flex w-full min-w-0 items-center gap-1.5 sm:ml-auto sm:w-auto sm:min-w-[320px] sm:flex-1 sm:justify-end">
                {!showTickler && !cards && (
                  <>
                    <div className="tech-transition flex min-w-0 max-w-sm flex-1 items-center gap-2 rounded-lg border border-border bg-card px-2.5 py-1.5 focus-within:border-primary/50">
                      <AppIcon name="Search" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                      <input
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        placeholder={`${filterWord()} ${VIEW_TITLES.inbox}…`}
                        aria-label={`${filterWord()} ${VIEW_TITLES.inbox}`}
                        data-page-filter={shellBarOn() ? VIEW_TITLES.inbox : undefined}
                        className="min-w-0 flex-1 bg-transparent text-base text-foreground placeholder:text-muted-foreground focus:outline-none sm:text-xs"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setSortOrder((o) => (o === "newest" ? "oldest" : "newest"))
                      }
                      className="tech-transition inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-border px-2 py-1.5 text-xs text-muted-foreground hover:text-foreground"
                      title="Toggle sort order"
                    >
                      <AppIcon name="ArrowDownUp" className="h-3.5 w-3.5" />
                      <span className="hidden lg:inline">
                        {sortOrder === "newest" ? "Newest" : "Oldest"}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setDensityPersist(density === "cards" ? "list" : "cards")
                      }
                      title={density === "cards" ? "Dense list view" : "Card view"}
                      className="tech-transition inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-border px-2 py-1.5 text-xs text-muted-foreground hover:text-foreground"
                    >
                      {density === "cards" ? (
                        <AppIcon name="LayoutList" className="h-3.5 w-3.5" />
                      ) : (
                        <AppIcon name="LayoutGrid" className="h-3.5 w-3.5" />
                      )}
                      {/* Beside the "List" of the PF-4 switch, a second "List" says nothing. */}
                      <span className={plain === "on" ? "sr-only" : "hidden lg:inline"}>
                        {density === "cards" ? "List" : "Cards"}
                      </span>
                    </button>
                  </>
                )}
                {tickler.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowTickler((v) => !v)}
                    title={TASK_WORDS.comesBack}
                    aria-label={`${TASK_WORDS.comesBack} ${tickler.length}`}
                    className={[
                      "tech-transition inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-1.5 text-xs font-medium",
                      showTickler
                        ? "bg-primary/15 text-primary"
                        : "text-muted-foreground hover:bg-secondary hover:text-foreground",
                    ].join(" ")}
                  >
                    <AppIcon name="CalendarClock" className="h-3.5 w-3.5" />
                    {/* The open list always says its name. Closed, the words need the room. */}
                    <span className={showTickler ? "" : "hidden min-[1400px]:inline"}>{TASK_WORDS.comesBack}&nbsp;</span>
                    {tickler.length}
                  </button>
                )}
                {!showTickler && !cards && (
                  <button
                    type="button"
                    disabled={!oldest}
                    onClick={() => oldest && startClarify(oldest.id)}
                    title="Start with the oldest one and decide where it goes"
                    className="tech-transition inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md bg-primary/10 px-2.5 py-1.5 text-xs font-medium text-primary hover:bg-primary/20 disabled:opacity-40"
                  >
                    <AppIcon name="Sparkles" className="h-3.5 w-3.5" />
                    {TASK_WORDS.sortNow}
                    <AppIcon name="ArrowRight" className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* List — full width, like Next Actions, so long captures read whole. */}
      <div className="flex-1 overflow-y-auto">
        <div className={`w-full px-4 py-4 sm:py-3 ${cards ? "max-sm:flex max-sm:min-h-full max-sm:flex-col" : ""}`}>
          {loading || plain === "asking" ? (
            // The shared skeleton, as Projects draws a load.
            <SkeletonRows count={6} />
          ) : showTickler ? (
            <TicklerList items={tickler} onUndefer={undeferItem} />
          ) : cards && cardRows.length ? (
            <SortCards
              rows={cardRows}
              kindOf={kindOf}
              paused={Boolean(clarifyModalOpen || quickCaptureOpen || promote || pasted || subtaskPrompt || deleting)}
              onDetails={(id) => {
                setDetailsId(id);
                openClarify(id);
              }}
            />
          ) : !hasRows || visible.length === 0 || cards ? (
            /* Inbox zero only when BOTH kinds are empty (S6g). The shared
               box, with this app's copy (`lib/emptyState.ts`). */
            <InboxEmptyState
              empty={!hasRows || cards}
              processed={processed}
              onMyTasks={plain === "on" ? () => (embedded ? router.push(MY_TASKS_HREF) : selectView("next")) : undefined}
            />
          ) : (
            <>
              {(search || dateFilter !== "all") && (
                <p className="mb-2 text-[11px] text-muted-foreground">
                  Showing {visible.length} of {allRows.length}
                </p>
              )}
              {density === "list" ? (
                <InboxTable
                  items={visible}
                  kindOf={kindOf}
                  onMove={(id) => setPromote({ id })}
                  cursorId={cursorId}
                  selectedIds={selectedIds}
                  onSelectToggle={toggleSelect}
                />
              ) : (
                <div className="flex flex-col gap-2">
                  {visible.map((item) => (
                    <InboxCard
                      key={item.id}
                      item={item}
                      kind={kindOf(item)}
                      onMove={() => setPromote({ id: item.id })}
                      cursor={cursorId === item.id}
                      selected={selectedIds.has(item.id)}
                      selectionMode={selectionActive}
                      editing={editingId === item.id}
                      onSelectToggle={(shift) => toggleSelect(item.id, shift)}
                      onEditStart={() => setEditingId(item.id)}
                      onEditEnd={() => setEditingId(null)}
                    />
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {/* The one-level undo toast is now global (<UndoToast/> in page.tsx) so it
          shows in every view — the inbox no longer renders its own. */}

      <ClarifyModal only={cards ? detailsId : null} />
    </div>
  );
}

/** Inbox zero, or "the filter hid everything": the shared box, this app's
 *  copy. The inbox filter row has no Clear control, so there is no action. */
function InboxEmptyState({ empty, processed, onMyTasks }: {
  empty: boolean;
  processed: number;
  /** PF-4 — the way out after the last one (§9f.7 item 8). */
  onMyTasks?: () => void;
}) {
  const copy = inboxEmptyCopy({ empty, processed });
  return (
    <EmptyState
      icon={copy.icon}
      message={copy.message}
      hint={copy.hint}
      tone={copy.tone}
      action={empty && onMyTasks ? { label: VIEW_TITLES.next, icon: "ListChecks", onClick: onMyTasks } : undefined}
      className="py-16"
    />
  );
}

function TicklerList({
  items,
  onUndefer,
}: {
  items: MyTask[];
  onUndefer: (id: string) => void;
}) {
  if (!items.length) {
    return (
      <p className="py-16 text-center text-sm text-muted-foreground">
        Nothing comes back on a date.
      </p>
    );
  }
  return (
    <>
      <p className="mb-3 text-[11px] text-muted-foreground">
        These are hidden from {VIEW_TITLES.inbox} until their date.
      </p>
      <div className="flex flex-col gap-2">
        {items.map((item) => (
          <div
            key={item.id}
            className="flex items-center gap-3 rounded-xl border border-border bg-card px-4 py-3"
          >
            <AppIcon name="CalendarClock" className="h-4 w-4 shrink-0 text-primary/70" />
            <div className="min-w-0 flex-1">
              <p data-ux="member" className="truncate text-sm text-foreground">{item.title}</p>
              <p className="text-[11px] text-muted-foreground">
                comes back {relativeTime(resurfacesAt(item))}
              </p>
            </div>
            <button
              type="button"
              onClick={() => onUndefer(item.id)}
              className="tech-transition inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-[11px] text-muted-foreground hover:text-foreground"
            >
              <AppIcon name="RotateCcw" className="h-3 w-3" />
              {TASK_WORDS.bringBack}
            </button>
          </div>
        ))}
      </div>
    </>
  );
}

function BulkBtn({
  icon: Icon,
  onClick,
  danger,
  children,
}: {
  icon: ThemedIcon;
  onClick: () => void;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={[
        "tech-transition inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 py-1 text-xs font-medium",
        danger
          ? "border-destructive/30 text-destructive hover:bg-destructive/10"
          : "border-border text-muted-foreground hover:bg-secondary hover:text-foreground",
      ].join(" ")}
    >
      <Icon className="h-3.5 w-3.5" />
      {children}
    </button>
  );
}
