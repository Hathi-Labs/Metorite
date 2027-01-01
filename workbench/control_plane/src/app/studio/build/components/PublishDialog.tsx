"use client";

/**
 * The Publish dialog of the Studio IDE (`ai_studio.md` §14, slice G5). It shows what changes in the
 * LIVE app before anything goes live: the diff of the live version against the stored draft, in plain
 * words. Publish sends the stored draft with its hash (`based_on`) and the hash of the code files that the member saw (`files_based_on`), so a draft that changed after the
 * dialog opened gets 409 and nothing is published. The honest line says what a publish makes.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import PreparedVersionBox from "@/components/studio/PreparedVersionPanel";
import type { Problem } from "@/lib/studio/draftProblems";
import { cleanName, diffLines, diffManifests, shownCount } from "@/lib/studio/manifestDiff";
import type { Levels } from "@/lib/studio/packageLevels";
import { OPEN_LIVE_APP } from "@/lib/studio/draftLive";
import { previewHref } from "@/lib/studio/packagePreview";
import {
  HONEST_LINE, MAX_NOTES, codeFilesLine, guardedClose, getVersionManifest, publishDraft, publishedWords, type FilesSeen, type PublishResult,
} from "@/lib/studio/publish";
import { readLabels } from "@/lib/studio/appAccessModel";
import { MOVE_PRESS, moveLines, offerMove, publishWithData, type MoveOffer } from "@/lib/studio/publishMove";
import { StudioOff } from "@/lib/studio/realDoor";

export interface PublishDialogProps {
  open: boolean;
  pkg: string;
  name: string;
  manifest: unknown;
  hash: string | null;
  /** The code files that the page shows now. The box freezes them when it opens. */
  files: FilesSeen;
  liveVersion: number | null;
  onClose: () => void;
  /** A publish landed: the page reads the draft again, so the badge follows. */
  onPublished: () => void;
  /** The press made a version that waits for the owner, so the list of the backups changed. */
  onPrepared?: () => void;
  /** The server refused: the Problems panel shows each error at its path. */
  onProblems: (problems: Problem[]) => void;
  onReload: () => void;
  /** The backup whose version waits for the owner (STU-MCP S3d), or null. Undefined while the page reads it. */
  preparedBackup: string | null | undefined;
}

type Live = { state: "loading" } | { state: "ready"; manifest: unknown; levels?: Levels } | { state: "error"; text: string };

/** The Publish box. A version that an agent prepared comes first (S3d), and the draft is one press away. */
export default function PublishDialog(p: PublishDialogProps) {
  // The page drops the id after the press, and the box must keep its result.
  const [held, setHeld] = useState<string | null>(null);
  const [aside, setAside] = useState<string | null>(null);
  const id = held ?? p.preparedBackup;
  const close = () => { setHeld(null); setAside(null); p.onClose(); };
  if (p.open && id === undefined) {
    return (
      <Modal open onClose={close} title="Publish" icon="Rocket" size="md">
        <p role="status" className="px-3 py-3 text-xs text-muted-foreground">Checking which version is ready…</p>
      </Modal>
    );
  }
  if (p.open && id != null && id !== aside) {
    return (
      <PreparedVersionBox key={id} pkg={p.pkg} name={p.name} backupId={id} onClose={close} onUseDraft={() => setAside(id)}
        onPublished={() => { setHeld(id); p.onPublished(); }} />
    );
  }
  return <DraftDialog {...p} onClose={close} onPrepared={(made) => { setAside(null); setHeld(made); p.onPrepared?.(); }} />;
}

function DraftDialog(p: Omit<PublishDialogProps, "onPrepared"> & { onPrepared: (backupId: string) => void }) {
  const [live, setLive] = useState<Live>({ state: "loading" });
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<PublishResult | null>(null);
  const [all, setAll] = useState(false);
  /** The offer to back up the data and publish, after a publish that the live data refused (STU-MCP S2b). */
  const [move, setMove] = useState<MoveOffer | null>(null);
  const turn = useRef(0);
  const refusal = useRef<HTMLDivElement>(null);
  const offerBox = useRef<HTMLElement>(null);
  // The draft the member saw when the box opened. A later poll never swaps it, so Publish sends THIS
  // hash and a draft that changed meanwhile gets 409.
  const [snap, setSnap] = useState<{ hash: string | null; manifest: unknown; liveVersion: number | null; files: FilesSeen } | null>(null);
  const { open, pkg, liveVersion } = p;

  // Reading the live version again each time the box opens keeps the diff true.
  useEffect(() => {
    if (!open) return;
    // `busy` is not reset here: the box cannot close while a publish runs, so a reopen never meets a stale one.
    setResult(null); setNotes(""); setAll(false); setMove(null); turn.current += 1;
    setSnap({ hash: p.hash, manifest: p.manifest, liveVersion, files: p.files });
    if (liveVersion === null) { setLive({ state: "ready", manifest: null }); return; }
    setLive({ state: "loading" });
    let stop = false;
    getVersionManifest(pkg, liveVersion).then(
      (found) => { if (!stop) setLive({ state: "ready", ...found }); },
      (e: unknown) => {
        if (stop) return;
        setLive({ state: "error", text: e instanceof StudioOff ? "This app is not available to you any more. Go back to Studio." : e instanceof Error ? e.message : "The live version did not load." });
      },
    );
    return () => { stop = true; };
    // A publish moves `liveVersion`, and the box must keep its result, so only an open or a new app reads again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, pkg]);

  // The body scrolls, and a refusal is its last part. With a long list the member would see nothing after
  // the press. The message comes last, so it wins when the offer below it does not fit too.
  useEffect(() => {
    offerBox.current?.scrollIntoView?.({ block: "nearest" });
    refusal.current?.scrollIntoView?.({ block: "nearest" });
  }, [result, move]);

  const seen = snap ?? { hash: p.hash, manifest: p.manifest, liveVersion, files: p.files };
  const seenLive = seen.liveVersion;
  const done = result?.kind === "published" ? result : null;
  const next = done ? done.version : (seenLive ?? 0) + 1;
  const first = seenLive === null;
  // A large app takes some time to compare, and each key press in the notes renders this box again.
  const draft = seen.manifest;
  const changes = useMemo(() => (live.state === "ready" ? diffManifests(live.manifest, draft, live.levels) : []), [live, draft]);
  // The label of the live version wins, because the member knows it.
  const labels = useMemo(() => new Map([draft, live.state === "ready" ? live.manifest : null]
    .flatMap((m) => [...readLabels(m)].map(([name, o]) => [name, o.label] as const))), [live, draft]);
  const cut = shownCount(changes, 12);
  const lines = diffLines(changes, all ? 100 : 12, first);
  const codeLine = codeFilesLine(seen.files.paths);
  const nothing = live.state === "ready" && !first && changes.length === 0 && !codeLine;
  const canPublish = live.state === "ready" && !nothing && !!seen.hash && seen.files.known && !busy && !done;

  /** Each press stays busy until this ends, so no press runs with an offer that is old. */
  const land = async (r: PublishResult) => {
    if (r.kind === "prepared") { p.onPrepared(r.backupId); return; }
    setResult(r);
    // The offer stays set after a publish, so the box never says again that no field can go.
    if (r.kind === "published") { p.onPublished(); return; }
    if (r.kind === "problems") p.onProblems(r.problems);
    // An agent can send records at any time, and a press can leave a backup. So each refusal reads the offer again.
    const next = (r.kind === "problems" ? r.move : undefined) ?? move;
    if (!next || r.kind === "stale") return;
    const resume = r.kind === "unknown" ? r.backupId : undefined;
    const mine = turn.current;
    const offer = await offerMove(pkg, next);
    if (mine !== turn.current) return;
    // With no list the box keeps its offer, and it still knows the press that got no answer.
    const kept = typeof offer !== "string" ? offer : offer === "unread" || resume ? move : null;
    setMove(kept && resume ? { ...kept, resume } : kept);
  };
  const sendWithData = () => {
    if (!seen.hash || !seen.files.known || busy || !move) return;
    setBusy(true); setResult(null);
    void publishWithData(pkg, { notes, basedOn: seen.hash, filesBasedOn: seen.files.sha, offer: move }).then(land).finally(() => setBusy(false));
  };

  const send = () => {
    if (!seen.hash || !seen.files.known || busy) return;
    setBusy(true); setResult(null); setMove(null);
    publishDraft(pkg, notes, seen.hash, seen.files.sha).then(
      land,
      (e: unknown) => {
        setResult({ kind: "failed", message: e instanceof StudioOff ? "This app is not available to you any more. Nothing was published. Go back to Studio." : "Studio could not publish. Nothing was published. Press Publish again." });
      },
    ).finally(() => setBusy(false));
  };

  return (
    <Modal open={open} onClose={() => guardedClose(busy, p.onClose)} title={`Publish version ${next} of «${cleanName(p.name) || "this app"}»`} icon="Rocket" size="md">
      {/* The list has no fixed length, so it scrolls here, and the buttons stay in view. */}
      <div className="min-h-0 space-y-3 overflow-y-auto px-3 py-3 text-xs" data-publish-dialog>
        {!done ? (
          <section aria-label="What changes in the live app">
            <h3 className="mb-1 font-medium text-foreground">What changes in the live app</h3>
            {live.state === "loading" ? <p role="status" className="text-muted-foreground">Reading the live version…</p> : null}
            {live.state === "error" ? <p role="alert" className="text-destructive">{live.text}</p> : null}
            {nothing ? <p className="text-muted-foreground">Nothing would change. The draft equals live version {seenLive}.</p> : null}
            {live.state === "ready" && !nothing && lines.length === 0 && !codeLine ? (
              <p className="text-muted-foreground">The app has no record types, views or actions yet. Publish still makes version {next}.</p>
            ) : null}
            {live.state === "ready" && codeLine ? (
              <p className="mb-2 break-words text-foreground" data-publish-code>
                {changes.length === 0 ? "The record types, views and actions stay as they are. " : ""}{codeLine}
              </p>
            ) : null}
            {lines.length > 0 ? (
              <>
                <p className="mb-1 text-muted-foreground">{first ? "This first version:" : `This version, against live version ${seenLive}:`}</p>
                <ul className="list-disc space-y-0.5 pl-4 text-foreground">
                  {lines.map((l, i) => <li key={i} className="break-words">{l}</li>)}
                </ul>
                {!all && changes.length > cut ? (
                  <button type="button" className="mt-1 text-primary underline" onClick={() => setAll(true)}>Show all ({changes.length - cut} more)</button>
                ) : null}
              </>
            ) : null}
          </section>
        ) : null}
        {move ? null : <p className="rounded-md border border-border bg-secondary/50 px-2.5 py-2 text-muted-foreground">{HONEST_LINE}</p>}
        {!done ? (
          <label className="block">
            <span className="mb-1 block font-medium text-foreground">Release notes (optional)</span>
            <textarea value={notes} maxLength={MAX_NOTES} rows={3} onChange={(e) => setNotes(e.target.value)} disabled={busy}
              className="w-full rounded-md border border-border bg-background px-2 py-1.5 text-xs" />
            <span className="text-muted-foreground">{notes.length} of {MAX_NOTES} characters</span>
          </label>
        ) : null}
        {done ? (
          <div role="status" className="space-y-2 text-foreground">
            <p>{publishedWords(done)}</p>
            {done.opened?.map((line) => <p key={line} data-publish-opened>{line}</p>)}
            <Button size="sm" icon="ExternalLink" href={previewHref(pkg)}>{OPEN_LIVE_APP}</Button>
          </div>
        ) : null}
        {result && result.kind !== "published" && result.kind !== "prepared" ? (
          <div ref={refusal} role="alert" className="scroll-mb-3 flex flex-wrap items-center gap-2 text-destructive">
            <span className="min-w-0 break-words">{result.message}</span>
            {result.kind === "stale" || result.kind === "unknown" ? (
              <Button size="sm" variant="secondary" icon="RefreshCw" onClick={() => { p.onReload(); p.onClose(); }}>Reload</Button>
            ) : null}
          </div>
        ) : null}
        {move && !done ? (
          <section ref={offerBox} aria-label="Move the data" className="scroll-mb-3 space-y-1.5 rounded-md border border-warning/40 bg-warning/5 px-2.5 py-2 text-foreground" data-publish-move>
            {moveLines(move, labels).map((line) => <p key={line} className="break-words">{line}</p>)}
          </section>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border px-3 py-2">
        <Button size="sm" variant="secondary" onClick={p.onClose} disabled={busy}>{done ? "Close" : "Cancel"}</Button>
        {!done && move ? (
          <Button size="sm" icon="Rocket" loading={busy} disabled={!canPublish} onClick={sendWithData}>{MOVE_PRESS}</Button>
        ) : null}
        {!done && !move ? <Button size="sm" icon="Rocket" loading={busy} disabled={!canPublish} onClick={send}>Publish version {next}</Button> : null}
      </div>
    </Modal>
  );
}
