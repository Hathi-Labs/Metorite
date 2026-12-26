"use client";

/**
 * The backups of the data of an app, in a sheet of the Studio IDE (`ai_studio.md` §6.9 "The page", STU-MCP
 * S3c, task 6509). Each row shows the date, the counts and the expiry, with Restore and Delete.
 *
 * Restore puts the whole app back, so it asks first in the shared `ConfirmDialog`. The dialog opens with
 * the focus on Cancel. It names each sensitive field that a role reads again, and no press restores before
 * that read (S3f, task 6864). The page reads the draft again after it. Fence: `dataBackups.test.ts`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";
import {
  EMPTY_LINE, LIST_FAILED, canRestoreRow, countsLine, deleteBackup, deleteCopy, doneLine, expiryLine, freshPrepared, listBackups,
  readRestore, restoreBackup, restorePress, restoreCopy, titleLine, type BackupList, type DataBackup, type RestoreChange,
} from "@/lib/studio/dataBackups";

/** The backups of an app. `shown` is false until the list says that this member may see them. */
export function useDataBackups(pkg: string) {
  const [{ list, shown }, setState] = useState<{ list: BackupList | null; shown: boolean }>({ list: null, shown: false });
  const good = useRef<BackupList | null>(null);
  const seq = useRef(0);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    const got = await listBackups(pkg);
    if (mine === seq.current) {
      // A failed read says nothing about the right, so the menu entry stays.
      setState((was) => ({ list: got, shown: got.kind === "failed" ? was.shown : got.kind === "rows" }));
      if (got.kind !== "failed") good.current = got;
    }
    return got;
  }, [pkg]);
  useEffect(() => { void load(); return () => { seq.current += 1; }; }, [load]);
  /** The prepared version of now. A failed read falls back to the last good list, however many reads failed. */
  const fresh = useCallback(() => freshPrepared(good.current, load), [load]);
  return { list, load, shown, fresh };
}

type Asked = { act: "restore" | "delete"; row: DataBackup; key: string;
  /** A press with this key got no result, so its job may run or be done. */
  ran?: boolean };

export default function BackupsSheet({ open, phone, onClose, pkg, dirty, list, load, onRestored }: {
  open: boolean; phone: boolean; onClose: () => void; pkg: string;
  /** The member has an edit that is not saved. A restore drops it. */
  dirty: boolean;
  list: BackupList | null; load: () => Promise<BackupList>;
  /** A restore landed. The page reads the draft again. */
  onRestored: () => void;
}) {
  const [asked, setAsked] = useState<Asked | null>(null);
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<{ message: string; lines: string[] } | null>(null);
  /** What the restore opens and closes. Null until the server said it, and then the press restores nothing. */
  const [change, setChange] = useState<RestoreChange | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const stop = useRef<AbortController | null>(null);
  useEffect(() => () => stop.current?.abort(), []);
  useEffect(() => { if (open) void load(); }, [open, load]);

  const ask = (act: Asked["act"], row: DataBackup) => {
    setProblem(null);
    setSaid(null);
    setAsked({ act, row, key: crypto.randomUUID() });
    if (act === "restore") void check(row);
  };

  /** Read what the restore opens. `keep`: the box still shows why the last press was refused. */
  async function check(row: DataBackup, keep = false) {
    const run = new AbortController();
    stop.current?.abort();
    stop.current = run;
    setChange(null);
    setChecking(true);
    if (!keep) setProblem(null);
    const got = await readRestore(pkg, row.id);
    if (run.signal.aborted) return;
    setChecking(false);
    if (typeof got !== "string") setChange(got);
    else if (!keep) setProblem({ message: got, lines: [] });
  }

  const close = () => {
    stop.current?.abort();
    setChecking(false);
    setAsked(null);
  };

  async function confirm() {
    if (!asked) return;
    const press = asked.act === "restore" ? restorePress(change, asked.row.id, busy || checking) : null;
    if (busy || press === "wait") return;
    if (press === "read") { await check(asked.row); return; }
    const run = new AbortController();
    stop.current = run;
    setBusy(true);
    setProblem(null);
    if (press === null) {
      const failed = await deleteBackup(pkg, asked.row.id);
      if (run.signal.aborted) return;
      setBusy(false);
      if (failed) { setProblem({ message: failed, lines: [] }); return; }
      setAsked(null);
      await load();
      return;
    }
    const end = await restoreBackup(pkg, press, asked.key, { signal: run.signal, ran: asked.ran });
    if (run.signal.aborted) return;
    setBusy(false);
    if (end.kind === "done") {
      setAsked(null);
      setSaid(doneLine(end.done));
      onRestored();
      await load();
      return;
    }
    setProblem({ message: end.message, lines: end.kind === "refused" ? end.problems : [] });
    // The refused job is over, so the next press starts a new one.
    if (end.kind === "refused") {
      setAsked({ ...asked, key: crypto.randomUUID(), ran: false });
      // The app can differ now, so the box reads the change again.
      void check(asked.row, true);
      // A refusal can keep the backup, so its expiry changes.
      await load();
    } else {
      // The key stays. The list shows the copy that the restore made first, when it ran.
      setAsked({ ...asked, ran: true });
      await load();
    }
  }

  const restore = asked?.act === "restore" ? restoreCopy(asked.row, dirty) : null;
  const copy = restore ?? (asked ? { ...deleteCopy(asked.row), note: null } : null);
  const rows = list?.kind === "rows" ? list : null;
  return (
    <>
      <Modal open={open} onClose={() => { if (!busy) onClose(); }} title="Backups" icon="DatabaseBackup" size="md" placement={phone ? "sheet" : "end"}
        closeLabel="Close the backups">
        <div className="max-h-[60vh] overflow-y-auto" data-backups-sheet>
          {said ? <p role="status" className="border-b border-border px-3 py-2 text-xs text-foreground">{said}</p> : null}
          {list?.kind === "failed" ? (
            <div className="space-y-1 px-3 py-2">
              <p role="status" className="text-xs text-muted-foreground">{LIST_FAILED}</p>
              <Button variant="secondary" size="sm" onClick={() => { void load(); }}>Try again</Button>
            </div>
          ) : null}
          {rows && rows.rows.length === 0 ? <p className="px-3 py-2 text-xs text-muted-foreground">{EMPTY_LINE}</p> : null}
          {rows && rows.rows.length > 0 ? (
            <ul className="flex flex-col gap-0.5 px-1 py-1">
              {rows.rows.map((b) => {
                const ends = expiryLine(b);
                return (
                  <li key={b.id} className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-secondary/50">
                    <div className="min-w-0 flex-1">
                      <div className="text-xs text-foreground">{titleLine(b)}</div>
                      <div className="text-xs text-muted-foreground">{countsLine(b)}</div>
                      {ends ? <div className="text-xs text-muted-foreground">{ends}</div> : null}
                    </div>
                    {rows.canRestore && canRestoreRow(b) ? (
                      <Button variant="secondary" size="sm" aria-label={`Restore the backup of ${titleLine(b)}`} onClick={() => ask("restore", b)}>
                        Restore
                      </Button>
                    ) : null}
                    {b.state !== "running" ? (
                      <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Delete the backup of ${titleLine(b)}`} onClick={() => ask("delete", b)} />
                    ) : null}
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>
      </Modal>
      <ConfirmDialog open={asked !== null} title={copy?.title ?? "Restore this backup?"} subject={copy?.subject} body={copy?.body ?? ""}
        note={copy?.note} confirmLabel={restore ? "Restore" : "Delete backup"} icon={restore ? "History" : "Trash2"}
        defaultFocus="cancel" busy={busy} confirmDisabled={checking}
        onCancel={() => { if (!busy) close(); }} onConfirm={() => { void confirm(); }}>
        {checking ? <p role="status" className="text-xs text-muted-foreground">Checking what this restore opens.</p> : null}
        {restore && change && change.ends.length > 0 ? (
          <ul aria-label="What the undo does not bring back" className="max-h-40 space-y-1 overflow-y-auto text-xs text-foreground" data-restore-ends>
            {change.ends.map((line) => <li key={line} className="break-words">{line}</li>)}
          </ul>
        ) : null}
        {restore && change && change.opens.length + change.closes.length > 0 ? (
          <section aria-label="Who sees what after this restore" className="text-xs text-foreground" data-restore-opens>
            <h3 className="mb-1 font-medium">Who sees what after this restore</h3>
            <ul className="max-h-40 list-disc space-y-0.5 overflow-y-auto pl-4">
              {[...change.opens, ...change.closes].map((line) => <li key={line} className="break-words">{line}</li>)}
            </ul>
          </section>
        ) : null}
        {busy && restore ? <p role="status" className="text-xs text-muted-foreground">Restoring. A large app can take some minutes.</p> : null}
        {problem ? (
          <div role="alert" className="space-y-1 rounded-md bg-destructive/10 px-2 py-1 text-xs text-destructive">
            <p>{problem.message}</p>
            {problem.lines.length > 0 ? <ul className="list-disc pl-4">{problem.lines.map((l, i) => <li key={i}>{l}</li>)}</ul> : null}
          </div>
        ) : null}
      </ConfirmDialog>
    </>
  );
}
