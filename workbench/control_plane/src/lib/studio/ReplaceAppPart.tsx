"use client";

/**
 * "Replace an app" in the upload panel (STU-MCP S2b, task 6521, `ai_studio.md` §6.9 "S2b").
 *
 * The interaction. The member chooses one of their apps. Studio then says what the folder changes in the
 * draft and in the live data, and writes nothing. One press replaces the draft. When the shape of the live
 * data changes, the same press makes a backup first, and a backup that fails stops it. Publish stays a
 * press of its own in Studio. The rules are in `folderReplace.ts`, and this file draws them.
 */
import { useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import ShowMore from "@/components/ui/ShowMore";
import { AnswerResult, CheckResult } from "./uploadParts";
import { day, type DataBackup } from "./dataBackups";
import {
  REPLACE_WORDS, backsUpFirst, backupLines, backupZip, checkReplace, editedLines, makeBackup, needsMigration, newName, newPartLines,
  readDataRight, replaceDraft, sameFolder, zipFileName, type DataRight, type ReplaceApp, type ReplaceChanges, type ShapeChange,
} from "./folderReplace";
import type { FolderCheck, UploadRefusal } from "./folderUpload";

type At =
  | { at: "pick" }
  | { at: "checking" }
  | { at: "problems"; check: FolderCheck }
  | { at: "refused"; refusal: UploadRefusal }
  | { at: "ready"; base: string; changes: ReplaceChanges; check: FolderCheck; right: DataRight }
  | { at: "done" };

const RUN_WORDS = { backup: "Making the backup...", save: "Replacing the draft..." } as const;

export default function ReplaceAppPart({ apps, files, first, onOpen, onBusy }: {
  apps: readonly ReplaceApp[];
  files: Record<string, string>;
  /** The app that the panel opens with, or null. */
  first: string | null;
  onOpen: (id: string) => void;
  /** A write runs, so the panel locks its other controls. */
  onBusy: (busy: boolean) => void;
}) {
  const [app, setApp] = useState<ReplaceApp | null>(null);
  const [state, setState] = useState<At>({ at: "pick" });
  const [run, setRun] = useState<"backup" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<UploadRefusal | null>(null);
  const [backup, setBackup] = useState<DataBackup | null>(null);
  // The newest pick wins, and an answer that comes after the panel went sets nothing.
  const seq = useRef(0);
  const stop = useRef<AbortController | null>(null);
  useEffect(() => () => { seq.current += 1; stop.current?.abort(); }, []);

  async function check(next: ReplaceApp, note: string | null = null) {
    const mine = ++seq.current;
    setApp(next);
    setError(note);
    setRefusal(null);
    setState({ at: "checking" });
    const answer = await checkReplace(next.id, files);
    if (mine !== seq.current) return;
    if (!answer.ok) { setState({ at: "refused", refusal: answer.refusal }); return; }
    if (!("base" in answer.found)) { setState({ at: "problems", check: answer.found }); return; }
    const { base, changes, check: found } = answer.found;
    const right = needsMigration(changes) ? await readDataRight(next.id) : "none";
    if (mine !== seq.current) return;
    setState({ at: "ready", base, changes, check: found, right });
  }

  useEffect(() => {
    const start = apps.find((a) => a.id === first);
    // After the effect and one time: a strict mount runs the effect twice, and the first one ends here.
    let on = true;
    void Promise.resolve().then(() => { if (on && start) void check(start); });
    return () => { on = false; };
    // Only the app that the panel opens with is checked here. Each later one is a choice.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function choose(id: string) {
    const next = apps.find((a) => a.id === id);
    if (!next || run) return;
    setBackup(null);
    void check(next);
  }

  async function press() {
    if (!app || state.at !== "ready" || run) return;
    const mine = seq.current;
    setError(null);
    setRefusal(null);
    if (needsMigration(state.changes) && state.right === "failed") { await check(app); return; }
    onBusy(true);
    try {
      let held = backup;
      if (backsUpFirst(state.changes, state.right) && !held) {
        setRun("backup");
        const abort = new AbortController();
        stop.current = abort;
        const made = await makeBackup(app.id, { signal: abort.signal });
        if (mine !== seq.current) return;
        if (typeof made === "string") { setError(made); return; }
        held = made;
        // A second press after a failed save uses the same backup.
        setBackup(made);
      }
      setRun("save");
      const end = await replaceDraft(app.id, state.base, files);
      if (mine !== seq.current) return;
      if (end.kind === "stale") { setRun(null); await check(app, REPLACE_WORDS.stale); return; }
      if (end.kind === "refused") { setRefusal(end.refusal); return; }
      if (held) setState({ at: "done" });
      else onOpen(app.id);
    } finally {
      if (mine === seq.current) setRun(null);
      onBusy(false);
    }
  }

  const same = state.at === "ready" && sameFolder(state.changes);
  const renamed = app ? newName(files, app.name) : null;
  return (
    <div className="flex flex-col gap-3" data-replace-app="" data-replace-state={state.at}>
      <SelectButton
        label={REPLACE_WORDS.pick}
        value={app?.id ?? ""}
        options={[
          { value: "", label: REPLACE_WORDS.pick, disabled: true },
          ...apps.map((a) => ({ value: a.id, label: a.name, ...(a.live ? {} : { hint: REPLACE_WORDS.notLive }) })),
        ]}
        onChange={choose}
        disabled={run !== null || state.at === "done"}
        widthClass="max-w-full sm:max-w-80"
      />
      <span role="status" className="text-xs text-muted-foreground empty:hidden">
        {state.at === "checking" ? "Checking what changes..." : run ? RUN_WORDS[run] : ""}
      </span>
      {error && <p role="alert" className="break-words text-sm text-destructive" data-replace-error="">{error}</p>}
      {state.at === "problems" && <CheckResult check={state.check} />}
      {state.at === "refused" && <AnswerResult refusal={state.refusal} onOpen={onOpen} />}
      {refusal && <AnswerResult refusal={refusal} onOpen={onOpen} />}
      {state.at === "ready" && app && (
        <>
          {same
            ? <p className="text-sm text-muted-foreground" data-replace-same="">{REPLACE_WORDS.same}</p>
            : <ChangeList changes={state.changes} renamed={renamed} right={state.right} />}
          <div className="flex justify-end">
            <Button variant="primary" size="sm" loading={run !== null} disabled={same || run !== null} onClick={() => void press()} data-replace-press="">
              {backsUpFirst(state.changes, state.right) && !backup ? REPLACE_WORDS.backupReplace : REPLACE_WORDS.replace}
            </Button>
          </div>
        </>
      )}
      {state.at === "done" && app && backup && <ReplaceDone app={app} backup={backup} onOpen={() => onOpen(app.id)} />}
    </div>
  );
}

const FILE_GROUPS = [["added", "Added"], ["changed", "Changed"], ["removed", "Removed"]] as const;

function Shapes({ lead, items }: { lead: string; items: ShapeChange[] }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="text-sm text-foreground">{lead}</p>
      <ul className="list-disc pl-5 text-xs text-foreground">
        {items.map((p, i) => <li key={`${i}:${p.message}`} className="break-words">{p.message}</li>)}
      </ul>
    </div>
  );
}

/** What the press changes: the files of the draft, then the data of the live app. */
export function ChangeList({ changes, renamed, right }: { changes: ReplaceChanges; renamed: string | null; right: DataRight }) {
  const parts = [...newPartLines(changes), ...editedLines(changes)];
  return (
    <div className="flex flex-col gap-3" data-replace-changes="">
      <ShowMore>
        <div className="flex flex-col gap-3">
          {FILE_GROUPS.map(([key, word]) => changes[key].length > 0 && (
            <section key={key} className="flex flex-col gap-1" data-replace-files={key}>
              <h4 className="text-xs font-medium text-muted-foreground">{`${word} (${changes[key].length})`}</h4>
              <ul className="list-disc pl-5 text-xs text-foreground">
                {changes[key].map((p) => <li key={p} className="break-all">{p}</li>)}
              </ul>
            </section>
          ))}
          {changes.kept.length > 0 && (
            <p className="break-words text-xs text-muted-foreground" data-replace-kept="">
              {`The app keeps its logic files: ${changes.kept.join(", ")}.`}
            </p>
          )}
        </div>
      </ShowMore>
      {renamed && <p className="break-words text-sm text-foreground" data-replace-name="">{`The app gets the name "${renamed}".`}</p>}
      {parts.length > 0 && (
        <ul className="flex flex-col gap-0.5 text-sm text-foreground" data-replace-new="">
          {parts.map((l) => <li key={l} className="break-words">{l}</li>)}
        </ul>
      )}
      {(changes.shape.length > 0 || changes.refused.length > 0) && (
        <div className="flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/5 px-3 py-2" data-replace-data="">
          {changes.shape.length > 0 && <Shapes lead={REPLACE_WORDS.shapeLead} items={changes.shape} />}
          {backupLines(changes, right).map((l) => (
            <p key={l} className="break-words text-sm text-foreground" data-replace-backup="">{l}</p>
          ))}
          {changes.refused.length > 0 && <Shapes lead={REPLACE_WORDS.refusedLead} items={changes.refused} />}
        </div>
      )}
      <p className="text-xs text-muted-foreground">{REPLACE_WORDS.draftOnly}</p>
    </div>
  );
}

/** The end of a replace with a backup: the data for the coding agent, and the draft. */
export function ReplaceDone({ app, backup, onOpen }: { app: ReplaceApp; backup: DataBackup; onOpen: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [left, setLeft] = useState<string[]>([]);

  async function download() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const zip = await backupZip(app.id, app.name, backup);
      setLeft(zip.left);
      const url = URL.createObjectURL(new Blob([zip.bytes], { type: "application/zip" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = zipFileName(app.name);
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch {
      setError(REPLACE_WORDS.downloadFailed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div role="status" className="flex flex-col gap-3" data-replace-done="">
      <p className="break-words text-sm text-foreground">
        {`The draft of "${app.name}" is replaced. The live app and its records did not change.`}
      </p>
      <p className="break-words text-sm text-foreground" data-replace-kept-until="">
        {`The backup is ready. It is in the Backups list of the app${backup.expiresAt ? ` until ${day(backup.expiresAt)}` : ""}.`}
      </p>
      <p className="break-words text-xs text-muted-foreground">
        To move records into the new shape, download the data and give it to your coding agent. The zip holds a README with the steps.
        Without that, Publish keeps each record as it is and takes out the removed fields.
      </p>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {left.length > 0 && (
        <div className="text-xs text-foreground" data-replace-left="">
          <span>The zip leaves out these files:</span>
          <ul className="mt-0.5 max-h-40 list-disc overflow-y-auto pl-5">
            {left.map((l) => <li key={l} className="break-words">{l}</li>)}
          </ul>
        </div>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" size="sm" icon="Download" loading={busy} disabled={busy} onClick={() => void download()} data-replace-download="">
          {REPLACE_WORDS.download}
        </Button>
        <Button variant="primary" size="sm" onClick={onOpen}>{REPLACE_WORDS.open}</Button>
      </div>
    </div>
  );
}
