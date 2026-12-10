"use client";

/**
 * The Files tab of the Studio IDE: one draft file at a time, as TypeScript or TSX, in the Monaco
 * editor of the Workshop (G8c, `ai_studio_rows/G8.md`).
 *
 * Interaction: a member picks a file in the Explorer, edits it, and presses Save. Add, Rename and
 * Delete change the map of files in the editor state, and one Save sends the whole map with the hash
 * that the read gave. A member who has no code right sees the files read only, with the plain sentence
 * of the refusal. Clear all stays on: a member without the right can still empty the draft. A 409
 * loads the newer files and says so. CE-3a: a member who opens a file under `modules/` sees it read
 * only, with one sentence, and Rename and Delete are off. Clear all keeps the module files. The tab makes no call: `useDraftFiles` holds the state and the
 * two calls (`draftFiles.ts`).
 */
import { useState } from "react";

import CodeEditor from "@/components/CodeEditor";
import UnsavedMark from "@/components/UnsavedMark";
import CardMenu from "@/components/studio/CardMenu";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import { filesAsk, moduleEntries } from "@/lib/studio/draftFiles";
import { clashNotice, moduleNotice } from "@/lib/studio/draftFilesState";
import type { DraftFiles } from "@/lib/studio/useDraftFiles";

type Form = { kind: "add" | "rename"; value: string } | null;
type Ask = "delete" | "clear" | "revert" | null;

/**
 * `languageOf` gives the Monaco language of a file (ONE-1a, flag on only). Absent, each file is
 * TypeScript, as before. `compact` (STU-CF-R2) is the one-row head of the one IDE: the path, Save,
 * and each other file action in one menu.
 */
export default function FilesTab({ draft, languageOf, compact = false }: { draft: DraftFiles; languageOf?: (path: string) => string; compact?: boolean }) {
  const { state, files, dirty, readOnly, locked, notice } = draft;
  const { selected, saving, rev } = state;
  const [form, setForm] = useState<Form>(null);
  const [ask, setAsk] = useState<Ask>(null);
  const count = Object.keys(files).length;
  const clearable = count - Object.keys(moduleEntries(files)).length;
  const moduleLine = moduleNotice(state);
  const clashLine = clashNotice(state);
  const text = selected !== null && Object.prototype.hasOwnProperty.call(files, selected) ? files[selected] : null;
  const words = ask ? filesAsk(ask, ask === "clear" ? clearable : count, selected) : null;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    const ok = form.kind === "add" ? draft.add(form.value) : selected !== null && draft.rename(selected, form.value);
    if (ok) setForm(null);
  };

  // The compact menu lists only the actions that can run now.
  const named = !locked && selected !== null && moduleLine === null;
  const menu = [
    ...(locked ? [] : [{ label: "Add file", icon: "FilePlus", onSelect: () => setForm({ kind: "add", value: "" }) }]),
    ...(named ? [
      { label: "Rename", icon: "Pencil", onSelect: () => setForm({ kind: "rename", value: selected ?? "" }) },
      { label: "Delete", icon: "Trash2", onSelect: () => setAsk("delete"), danger: true },
    ] : []),
    ...(!dirty || saving ? [] : [{ label: "Revert", icon: "Undo2", onSelect: () => setAsk("revert") }]),
    ...(saving || (clearable === 0 && !dirty) ? [] : [{ label: "Clear all", icon: "Eraser", onSelect: () => setAsk("clear"), danger: true }]),
  ];

  return (
    <div className="flex h-full min-h-64 flex-col" data-files-tab>
      {compact ? (
        <div className="flex items-center gap-2 border-b border-border px-3 py-1">
          <p className="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground" data-file-path>{selected ?? "Files"}</p>
          {dirty ? <UnsavedMark label /> : null}
          {dirty ? <Button size="sm" icon="Save" loading={saving} disabled={locked} onClick={draft.save} title="Save (Ctrl+S or Cmd+S in the editor)">Save</Button> : null}
          {menu.length ? <CardMenu name={selected ?? "the files"} items={menu} /> : null}
        </div>
      ) : (
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-1.5">
        {dirty ? <UnsavedMark label /> : <span className="text-xs text-muted-foreground">No unsaved changes</span>}
        <span className="flex-1" />
        <Button size="sm" variant="secondary" icon="FilePlus" disabled={locked} onClick={() => setForm({ kind: "add", value: "" })}>Add file</Button>
        <Button size="sm" variant="secondary" icon="Pencil" disabled={locked || selected === null || moduleLine !== null}
          onClick={() => setForm({ kind: "rename", value: selected ?? "" })}>Rename</Button>
        <Button size="sm" variant="secondary" icon="Trash2" disabled={locked || selected === null || moduleLine !== null} onClick={() => setAsk("delete")}>Delete</Button>
        <Button size="sm" variant="secondary" icon="Eraser" disabled={saving || (clearable === 0 && !dirty)} onClick={() => setAsk("clear")}>Clear all</Button>
        <Button size="sm" variant="secondary" icon="Undo2" disabled={!dirty || saving} onClick={() => setAsk("revert")}>Revert</Button>
        <Button size="sm" icon="Save" loading={saving} disabled={!dirty || locked} onClick={draft.save} title="Save (Ctrl+S or Cmd+S in the editor)">Save</Button>
      </div>
      )}
      {readOnly ? (
        <p role="status" data-files-readonly className="border-b border-border bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
          The files are read only. {readOnly}
        </p>
      ) : null}
      {form ? (
        <form onSubmit={submit} className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-1.5">
          <Input aria-label={form.kind === "add" ? "Path of the new file" : "New path of the file"} inputSize="sm" className="min-w-0 flex-1 font-mono"
            placeholder="screens/Scan.tsx" autoFocus value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} />
          <Button size="sm" type="submit" icon="Check">{form.kind === "add" ? "Add" : "Rename"}</Button>
          <Button size="sm" variant="secondary" type="button" onClick={() => setForm(null)}>Cancel</Button>
        </form>
      ) : null}
      {clashLine ? (
        <p role="alert" data-files-clash className="border-b border-border bg-destructive/5 px-3 py-1.5 text-xs text-destructive">
          {clashLine}
        </p>
      ) : null}
      {notice ? (
        <p role={notice.tone === "error" ? "alert" : "status"} data-files-notice
          className={`border-b border-border px-3 py-1.5 text-xs ${notice.tone === "error" ? "bg-destructive/5 text-destructive" : "text-muted-foreground"}`}>
          {notice.text}
        </p>
      ) : null}
      {selected !== null && text !== null ? (
        <>
          {compact ? null : <p className="truncate border-b border-border px-3 py-1 font-mono text-xs text-muted-foreground" data-file-path>{selected}</p>}
          {moduleLine ? (
            <p role="status" data-files-module className="border-b border-border bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
              {moduleLine}
            </p>
          ) : null}
          <div className="min-h-0 flex-1" data-code-editor>
            <FileEditor key={`${selected}:${rev}`} selected={selected} text={text} draft={draft}
              locked={locked || moduleLine !== null} languageOf={languageOf} />
          </div>
        </>
      ) : (
        <p role="status" className="p-4 text-sm text-muted-foreground">
          {count === 0
            ? readOnly ? "This draft has no files." : "This draft has no files yet. Press Add file to make the first one."
            : "Pick a file in the Explorer to open it."}
        </p>
      )}
      <ConfirmDialog open={ask !== null} title={words?.title ?? ""} subject={words?.subject} body={words?.body ?? ""}
        confirmLabel={words?.confirm ?? ""} cancelLabel={words?.cancel} icon={ask === "revert" ? "Undo2" : "Trash2"}
        onConfirm={() => {
          if (ask === "delete" && selected !== null) draft.remove(selected);
          if (ask === "clear") draft.clear();
          if (ask === "revert") draft.revert();
          setAsk(null);
        }}
        onCancel={() => setAsk(null)} />
    </div>
  );
}

/**
 * The one TypeScript editor of a draft file. `locked` is the read-only state of the tab: the gate
 * refuses, a save is in flight, or the file is part of a module (CE-3a).
 */
function FileEditor({ selected, text, draft, locked, languageOf }: {
  selected: string; text: string; draft: DraftFiles; locked: boolean; languageOf?: (path: string) => string;
}) {
  return (
    <CodeEditor path={selected} language={languageOf?.(selected) ?? "typescript"} value={text} readOnly={locked}
      onChange={(t) => draft.type(selected, t)} onSave={draft.save} />
  );
}
