"use client";

/**
 * The prepared version of an app in the Publish box (`ai_studio.md` §6.9 "The apps of other members", STU-MCP
 * S3d, task 6516). It shows what the migration does to the records, who gets the version, and what the
 * version asks for that the installed one did not. Each open mounts a new box, so it reads again.
 * Fence: `preparedVersion.test.ts`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { OPEN_LIVE_APP } from "@/lib/studio/draftLive";
import { cleanName } from "@/lib/studio/manifestDiff";
import { previewHref } from "@/lib/studio/packagePreview";
import {
  PREPARED_FAILED, askApproval, blockedLine, installLine, moveLine, pressPrepared, readPrepared, scopeName, sharedLine, staleLine, type PreparedRead,
} from "@/lib/studio/preparedVersion";
import { guardedClose } from "@/lib/studio/publish";

/** The prepared version of a backup, with its press. */
function usePreparedVersion(pkg: string, id: string, onPublished: () => void) {
  const [read, setRead] = useState<PreparedRead | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [asked, setAsked] = useState(false);
  const [done, setDone] = useState<number | null>(null);
  const seq = useRef(0);
  const stop = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    const got = await readPrepared(pkg, id);
    if (mine === seq.current) setRead(got);
  }, [pkg, id]);
  useEffect(() => { void load(); return () => { seq.current += 1; }; }, [load]);
  useEffect(() => () => stop.current?.abort(), []);

  const prepared = read?.kind === "ok" ? read.prepared : null;
  const press = async () => {
    if (!prepared || busy) return;
    const run = new AbortController();
    stop.current = run;
    setBusy(true); setProblem(null);
    const end = await pressPrepared(pkg, prepared, { signal: run.signal });
    if (run.signal.aborted) return;
    setBusy(false);
    if (end.kind === "done") { setDone(end.version); onPublished(); return; }
    setProblem(end.message);
    if (end.kind === "refused") await load();
  };
  const ask = async () => {
    if (!prepared || busy) return;
    setBusy(true); setProblem(null);
    const failed = await askApproval(pkg, prepared.version);
    setBusy(false);
    if (failed) { setProblem(failed); return; }
    setAsked(true);
    await load();
  };
  return { read, prepared, busy, problem, asked, done, load, press, ask, blocked: prepared ? blockedLine(prepared) : null };
}

type PreparedState = ReturnType<typeof usePreparedVersion>;

function PreparedVersionPanel({ state }: { state: PreparedState }) {
  const { read, prepared: p, blocked, busy, problem, done } = state;
  const reason = useRef<HTMLParagraphElement>(null);
  const refusal = useRef<HTMLParagraphElement>(null);
  // The body scrolls, and these lines are its last part (task 7437, as in `PublishDialog`). With a long list the
  // owner would see nothing after a refused press, or a closed press with no reason. The refusal comes last, so it wins.
  useEffect(() => {
    reason.current?.scrollIntoView?.({ block: "nearest" });
    refusal.current?.scrollIntoView?.({ block: "nearest" });
  }, [read, problem]);
  if (read === null) return <p role="status" className="text-muted-foreground">Reading the prepared version…</p>;
  if (read.kind === "failed") {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-destructive">
        <span className="min-w-0 break-words">{PREPARED_FAILED}</span>
        <Button size="sm" variant="secondary" onClick={() => { void state.load(); }}>Try again</Button>
      </div>
    );
  }
  if (done !== null) return null;
  if (!p) return <p role="status" className="text-muted-foreground">No version waits any more. It went live, or its backup is gone.</p>;
  const stale = staleLine(p);
  const shared = sharedLine(p.sharedPeople);
  const waits = p.needsApproval && (state.asked || p.review === "pending");
  return (
    <div className="space-y-3" data-prepared-version>
      <p className="text-foreground">
        An agent prepared version {p.version} and its data. Nothing changed yet. Your press publishes it for everyone below, in one step.
      </p>
      <section aria-label="What happens to the records">
        <h3 className="mb-1 font-medium text-foreground">What happens to the records</h3>
        <ul className="list-disc space-y-0.5 pl-4 text-foreground">
          {p.moves.map((m) => <li key={m.table} className="break-words">{moveLine(m)}</li>)}
        </ul>
        {p.removedTables.length > 0 ? (
          <p className="mt-1 break-words text-destructive">These tables go with all their records: {p.removedTables.join(", ")}.</p>
        ) : null}
        <p className="mt-1 text-muted-foreground">A backup of the current data stays, so you can undo this in Backups.</p>
      </section>
      {p.opens.length > 0 ? (
        <section aria-label="What this version opens">
          <h3 className="mb-1 font-medium text-foreground">What this version opens</h3>
          <ul className="list-disc space-y-0.5 pl-4 text-foreground">
            {p.opens.map((line) => <li key={line} className="break-words">{line}</li>)}
          </ul>
        </section>
      ) : null}
      <section aria-label="Who gets this version">
        <h3 className="mb-1 font-medium text-foreground">Who gets this version</h3>
        <ul className="space-y-1 text-foreground">
          {p.installs.map((i) => (
            <li key={i.scope} className="break-words">
              {installLine(i, p.version)}
              {i.widens.length > 0 ? (
                <ul aria-label={`New for ${scopeName(i.scope)}`} className="mt-0.5 space-y-0.5 pl-2">
                  {i.widens.map((w, at) => (
                    <li key={at} className="flex items-start gap-1.5"><Badge tone="warning" size="xs">New</Badge><span className="min-w-0 break-words">{w}</span></li>
                  ))}
                </ul>
              ) : null}
            </li>
          ))}
          {shared ? <li className="break-words">{shared}</li> : null}
          {p.closes.map((line) => <li key={line} className="break-words">{line}</li>)}
        </ul>
      </section>
      {stale ? <p className="break-words text-foreground">{stale}</p> : null}
      {blocked ? <p ref={reason} role="alert" className="scroll-mb-3 break-words text-destructive">{blocked}</p> : null}
      {!blocked && p.needsApproval ? (
        <p role="status" className="break-words text-foreground">
          {waits ? "This version waits for the approval of another member. Come back when it is approved."
            : p.review === "rejected" ? "A reviewer refused this version. Ask the agent for a new one."
              : "Another member with the right to publish must approve this version first."}
        </p>
      ) : null}
      {busy ? <p role="status" className="text-muted-foreground">Working. A large app can take some minutes.</p> : null}
      {problem ? <p ref={refusal} role="alert" className="scroll-mb-3 break-words text-destructive">{problem}</p> : null}
    </div>
  );
}

export default function PreparedVersionBox({ pkg, name, backupId, onClose, onUseDraft, onPublished }: {
  pkg: string; name: string; backupId: string;
  onClose: () => void;
  /** The owner leaves this version, and publishes the draft in its place. */
  onUseDraft: () => void;
  onPublished: () => void;
}) {
  const state = usePreparedVersion(pkg, backupId, onPublished);
  const { prepared, busy, done, blocked } = state;
  const canAsk = !!prepared && prepared.needsApproval && !state.asked && prepared.review === "auto";
  return (
    <Modal open onClose={() => guardedClose(busy, onClose)} icon="Rocket" size="md"
      title={prepared ? `Publish version ${prepared.version} of «${cleanName(name) || "this app"}»` : "Publish the prepared version"}>
      <div className="max-h-[70vh] space-y-3 overflow-y-auto px-3 py-3 text-xs" data-publish-dialog>
        <PreparedVersionPanel state={state} />
        {done !== null ? (
          <div role="status" className="space-y-2 text-foreground">
            <p>Version {done} is live for everyone who uses this app, and its records are migrated.</p>
            <Button size="sm" icon="ExternalLink" href={previewHref(pkg)}>{OPEN_LIVE_APP}</Button>
          </div>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border px-3 py-2">
        {done === null ? <Button size="sm" variant="ghost" disabled={busy} onClick={onUseDraft}>Publish the draft instead</Button> : null}
        <Button size="sm" variant="secondary" onClick={onClose} disabled={busy}>{done === null ? "Cancel" : "Close"}</Button>
        {done === null && canAsk ? (
          <Button size="sm" loading={busy} disabled={blocked !== null} onClick={() => { void state.ask(); }}>Ask for approval</Button>
        ) : null}
        {done === null && prepared && !prepared.needsApproval ? (
          <Button size="sm" icon="Rocket" loading={busy} disabled={blocked !== null} onClick={() => { void state.press(); }}>
            Publish version {prepared.version}
          </Button>
        ) : null}
      </div>
    </Modal>
  );
}
