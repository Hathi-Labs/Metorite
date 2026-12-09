"use client";

/**
 * The History list of the one IDE (`ai_studio.md` §6.3, G17, ONE-1c, task 5294): the shape of the
 * Workshop's CheckpointsPanel, over the revisions of G17. Newest first, with "Load more".
 * Restore asks to confirm, then reverts on top of the hash of the draft that shows now. The page
 * adopts the draft that the answer carries. The routes answer 404 while the flag is off for the
 * org, and then the panel draws nothing. Fence: `revisions.test.ts`, `RevisionsPanel.test.tsx`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import type { PackageDraft } from "@/lib/studio/packageDraft";
import {
  LIST_FAILED, appendPage, isLatest, listIsStale, listRevisions, relativeTime, restoreCopy, restoreRevision, revisionLine, whoLine,
  type Revision,
} from "@/lib/studio/revisions";

export interface RevisionsPanelProps {
  pkg: string;
  /** The draft that the page shows now. Its hash is the `based_on` of a restore. */
  draft: PackageDraft;
  /** The member has an edit that is not saved. A restore drops it. */
  dirty: boolean;
  /** The `files_based_on` of a restore, from the last files read. Null when no read is known: the guard is then left out. */
  filesBasedOn?: string | null;
  /** A restore landed. The page adopts the draft and reloads. */
  onRestored: (next: PackageDraft) => void;
  /** STU-CF-R2: the panel sits in a sheet that has its own title, so it draws no heading and no top rule. */
  bare?: boolean;
  /** STU-CF-R2: one press on "Undo last step" asks to restore the version before the current one. */
  undoStep?: boolean;
  /** STU-CF-R2: the words for an org with the revisions off. Absent, the panel draws nothing. */
  offLine?: string;
}

type View = { kind: "loading" } | { kind: "off" } | { kind: "failed" } | { kind: "rows"; rows: Revision[]; next: number | null };

export default function RevisionsPanel({ pkg, draft, dirty, filesBasedOn = null, onRestored, bare = false, undoStep = false, offLine }: RevisionsPanelProps) {
  const [view, setView] = useState<View>({ kind: "loading" });
  const [more, setMore] = useState(false);
  const [asked, setAsked] = useState<Revision | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [lines, setLines] = useState<string[]>([]);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  // Each read takes a number. Only the newest read may draw, and a reload ends a load more.
  const seq = useRef(0);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    setMore(false);
    const got = await listRevisions(pkg, null);
    if (!alive.current || !isLatest(mine, seq.current)) return;
    if (got.kind === "off") setView({ kind: "off" });
    else if (got.kind === "failed") setView({ kind: "failed" });
    else setView({ kind: "rows", rows: got.page.revisions, next: got.page.nextBefore });
  }, [pkg]);
  useEffect(() => { void load(); }, [load]);
  // A save, an Undo or a save of Mira moves the hash. The list then reads again, unless a restore runs.
  const seen = useRef<string | null | undefined>(undefined);
  const busyRef = useRef(false);
  busyRef.current = busy;
  useEffect(() => {
    // While a restore runs, `seen` stays, so the render after it ends sees a hash that moved meanwhile.
    if (busy) return;
    if (listIsStale(seen.current, draft.manifestHash, false)) void load();
    seen.current = draft.manifestHash;
  }, [draft.manifestHash, busy, load]);

  async function loadMore() {
    if (view.kind !== "rows" || view.next === null || more) return;
    setMore(true);
    const mine = seq.current;
    const got = await listRevisions(pkg, view.next);
    if (!alive.current || !isLatest(mine, seq.current)) return;
    setMore(false);
    if (got.kind === "page") setView((v) => (v.kind === "rows" ? { kind: "rows", rows: appendPage(v.rows, got.page), next: got.page.nextBefore } : v));
  }

  function close() { if (!busy) { setAsked(null); setProblem(null); setLines([]); } }

  async function confirm() {
    if (!asked || busy) return;
    setBusy(true);
    setProblem(null);
    setLines([]);
    const end = await restoreRevision(pkg, asked.seq, draft.manifestHash, draft, fetch, filesBasedOn);
    if (!alive.current) return;
    setBusy(false);
    if (end.kind === "restored") { setAsked(null); onRestored(end.draft); return; }
    if (end.kind === "off") { setAsked(null); setView({ kind: "off" }); return; }
    if (end.kind === "changed") { setProblem(end.message); void load(); return; }
    setProblem(end.message);
    setLines(end.problems);
  }

  if (view.kind === "off" && offLine) return <p role="status" className="px-3 py-2 text-xs text-muted-foreground">{offLine}</p>;
  if (view.kind === "off" || view.kind === "loading") return null;
  const copy = asked ? restoreCopy(asked, dirty) : null;
  return (
    <section aria-label="History" className={bare ? undefined : "border-t border-border"} data-revisions>
      {bare ? null : <h3 className="px-3 pt-2 text-xs font-medium text-muted-foreground">History</h3>}
      {undoStep && view.kind === "rows" && view.rows.length > 1 ? (
        <div className="px-3 pt-2">
          <Button variant="secondary" size="sm" icon="Undo2" onClick={() => { setProblem(null); setLines([]); setAsked(view.rows[1]); }}>
            Undo last step
          </Button>
        </div>
      ) : null}
      {view.kind === "failed" ? (
        <div className="space-y-1 px-3 py-2">
          <p role="status" className="text-xs text-muted-foreground">{LIST_FAILED}</p>
          <Button variant="secondary" size="sm" onClick={() => { void load(); }}>Try again</Button>
        </div>
      ) : view.rows.length === 0 ? (
        <p className="px-3 py-2 text-xs text-muted-foreground">No versions yet. Each save adds one.</p>
      ) : (
        <ul className="flex flex-col gap-0.5 px-1 py-1">
          {view.rows.map((r, i) => (
            <li key={r.seq} className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-secondary/50">
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs text-foreground">{revisionLine(r)}</div>
                <div className="truncate text-[10px] text-muted-foreground">{relativeTime(r.createdAt)} · {whoLine(r)}</div>
              </div>
              {i === 0 ? (
                <Badge tone="success" size="xs">Current</Badge>
              ) : (
                <Button variant="secondary" size="sm" aria-label={`Restore version ${r.seq}`} onClick={() => { setProblem(null); setLines([]); setAsked(r); }}>
                  Restore
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {view.kind === "rows" && view.next !== null ? (
        <div className="px-3 pb-2">
          <Button variant="ghost" size="sm" loading={more} onClick={() => { void loadMore(); }}>Load more</Button>
        </div>
      ) : null}
      <ConfirmDialog open={asked !== null} title={copy?.title ?? "Restore this version?"} body={copy?.body ?? ""} note={copy?.note}
        confirmLabel="Restore" confirmVariant="primary" icon="History" busy={busy} onCancel={close} onConfirm={() => { void confirm(); }}>
        {problem ? (
          <div role="alert" className="space-y-1 rounded-md bg-destructive/10 px-2 py-1 text-xs text-destructive">
            <p>{problem}</p>
            {lines.length > 0 ? <ul className="list-disc pl-4">{lines.map((l) => <li key={l}>{l}</li>)}</ul> : null}
          </div>
        ) : null}
      </ConfirmDialog>
    </section>
  );
}
