/**
 * The state of the Files branch (G8c). Pure: one step for each act of the member, with no call.
 * `useDraftFiles.ts` wires it to React and to the two calls of `draftFiles.ts`.
 *
 * The page holds the STORED files (`loaded`) and, beside it, the working copy (`edit`), which is
 * null until the first edit. A working copy equal to the stored files is no edit. The save sends
 * the working copy with the stored hash as `based_on`, so the server refuses a save over a newer
 * draft. Nothing here overwrites a newer draft: a 409 loads the stored files and drops the edit,
 * and the notice says so.
 */
import { isModulePath } from "./filePaths";
import {
  FILES_CHANGED, MODULE_READ_ONLY_LINE, addFile, deleteFile, moduleEntries, renameFile, sameFiles, setText, readOnlyLine,
  type CodeRefusal, type FileEdit, type FilesMap, type LoadedFiles, type SaveFilesResult,
} from "./draftFiles";

export interface FilesNotice {
  tone: "info" | "error";
  text: string;
}

export interface FilesState {
  /** "loading" until the first answer. "off" when the read gave 404. */
  load: "loading" | "ok" | "off" | "failed";
  loaded: LoadedFiles | null;
  /** The working copy, or null. */
  edit: FilesMap | null;
  selected: string | null;
  saving: boolean;
  notice: FilesNotice | null;
  /** A new number mounts a new editor, so Undo cannot bring back text of an older copy. */
  rev: number;
  /**
   * Set when the stored files changed a file that the member edits: the newer files, and the new
   * files of that read that joined the page. The save is then refused, and Revert shows `theirs`.
   */
  clash?: { theirs: LoadedFiles; joined: readonly string[] } | null;
}

export const CLASH_LINE =
  "A file that you edit also changed in the draft. Save cannot keep both, so copy your text first. Revert shows the new files.";

/** The warning of a clash, or null. */
export const clashNotice = (s: FilesState): string | null => (s.clash ? CLASH_LINE : null);

export const FILES_START: FilesState = { load: "loading", loaded: null, edit: null, selected: null, saving: false, notice: null, rev: 0 };

/** The files the page draws: the working copy, else the stored files. */
export const shownFiles = (s: FilesState): FilesMap => s.edit ?? s.loaded?.files ?? {};

export const isDirty = (s: FilesState): boolean => s.edit !== null && !sameFiles(s.edit, s.loaded?.files ?? {});

/** The refusal of the code-right gate, or null when the member may write. */
export const refusalOf = (s: FilesState): CodeRefusal | null => s.loaded?.refusal ?? null;

/** The plain sentence of the refusal, or null. The branch is read only when it is not null. */
export const readOnlyNotice = (s: FilesState): string | null => readOnlyLine(refusalOf(s));

/** CE-3a. The sentence for an open module file, which is read only, or null. */
export const moduleNotice = (s: FilesState): string | null =>
  s.selected !== null && isModulePath(s.selected) ? MODULE_READ_ONLY_LINE : null;

/** True when text, add and rename are off: the gate refuses, or a save is in flight. */
export const editLocked = (s: FilesState): boolean => s.saving || refusalOf(s) !== null;

/** The stored files arrived (first read, a reload, a 409). The edit is dropped. */
export function loadedStep(s: FilesState, loaded: LoadedFiles, notice: FilesNotice | null = null): FilesState {
  const selected = s.selected && Object.prototype.hasOwnProperty.call(loaded.files, s.selected) ? s.selected : null;
  return { ...s, load: "ok", loaded, edit: null, selected, saving: false, notice, rev: s.rev + 1, clash: null };
}

/**
 * A quiet re-read (STU-CF-R2): Mira writes files while the page is open. A read with the same hash
 * changes nothing, and so does a read during a save. With no unsaved edit the read is the new truth.
 * With an unsaved edit, the edit stays and Mira's files join it ({@link joinedStep}).
 */
export function refreshedStep(s: FilesState, loaded: LoadedFiles): FilesState {
  if (s.saving || s.clash?.theirs.sha === loaded.sha) return s;
  const clean = withoutJoined(s);
  if (clean === s && s.loaded && s.loaded.sha === loaded.sha) return s;
  return isDirty(clean) ? joinedStep(clean, loaded) : loadedStep(clean, loaded, s.notice);
}

/**
 * Take back the files that joined during a clash, before a newer read is compared. The draft can
 * return to its old content (an Undo, or a rename and back), and a joined file left in the working
 * copy would then come back with the next save. A joined file that the member changed stays.
 */
function withoutJoined(s: FilesState): FilesState {
  if (!s.clash || !s.loaded) return s;
  const stored = { ...s.loaded.files };
  const edit = s.edit ? { ...s.edit } : null;
  for (const p of s.clash.joined) {
    if (edit && edit[p] === stored[p]) delete edit[p];
    delete stored[p];
  }
  return { ...s, loaded: { ...s.loaded, files: stored }, edit, clash: null };
}

const has = (m: FilesMap, p: string): boolean => Object.prototype.hasOwnProperty.call(m, p);
const samePath = (a: FilesMap, b: FilesMap, p: string): boolean => has(a, p) === has(b, p) && a[p] === b[p];

/**
 * A newer read meets an unsaved edit. When Mira did not touch a file that the member edits, her files
 * come in and the edit sits on top of them, with the new hash. So her new file shows, and the save of
 * the member keeps it. When both changed one file, nothing of the two is merged: only her NEW files
 * come in and the old hash stays, so the save is refused and says that the files changed.
 */
function joinedStep(s: FilesState, next: LoadedFiles): FilesState {
  const base = s.loaded?.files ?? {};
  const edit = s.edit ?? {};
  const paths = [...new Set([...Object.keys(base), ...Object.keys(edit), ...Object.keys(next.files)])];
  const mine = paths.filter((p) => !samePath(base, edit, p));
  const clash = mine.some((p) => !samePath(base, next.files, p) && !samePath(edit, next.files, p));
  let loaded: LoadedFiles;
  let work: Record<string, string>;
  let held: FilesState["clash"] = null;
  if (clash) {
    const added = Object.fromEntries(paths.filter((p) => !has(base, p) && !has(edit, p)).map((p) => [p, next.files[p]]));
    loaded = { ...(s.loaded ?? next), files: { ...base, ...added } };
    work = { ...edit, ...added };
    held = { theirs: next, joined: Object.keys(added) };
  } else {
    loaded = next;
    work = { ...next.files };
    for (const p of mine) {
      if (has(edit, p)) work[p] = edit[p];
      else delete work[p];
    }
  }
  const selected = s.selected !== null && has(work, s.selected) ? s.selected : null;
  // A new number mounts a new editor, so only a change of the open file may take its place and its Undo.
  const moved = selected !== null && edit[selected] !== work[selected];
  return { ...s, load: "ok", loaded, edit: work, selected, rev: moved ? s.rev + 1 : s.rev, clash: held };
}

/** A read starts. Before the first answer the page says "loading", also on a retry. */
export function readingStep(s: FilesState): FilesState {
  return s.loaded ? s : { ...s, load: "loading", notice: null };
}

export function loadFailedStep(s: FilesState, off: boolean, message: string): FilesState {
  // A later failed read keeps the files on screen. Only the first read leaves the branch out.
  if (s.loaded) return { ...s, load: "ok", notice: { tone: "error", text: message } };
  return { ...s, load: off ? "off" : "failed", notice: off ? null : { tone: "error", text: message } };
}

const apply = (s: FilesState, r: FileEdit, selected: string | null | undefined, bump: boolean): FilesState => {
  if (!r.ok) return { ...s, notice: { tone: "error", text: r.message } };
  return {
    ...s, edit: r.files, selected: selected === undefined ? s.selected : selected, notice: null, rev: bump ? s.rev + 1 : s.rev,
  };
};

const gate = (s: FilesState): FilesState | null => {
  const line = readOnlyNotice(s);
  if (line) return { ...s, notice: { tone: "error", text: line } };
  return s.saving ? s : null;
};

export function selectStep(s: FilesState, path: string | null): FilesState {
  return { ...s, selected: path };
}

export function addStep(s: FilesState, path: string): FilesState {
  const g = gate(s);
  if (g) return g;
  const r = addFile(shownFiles(s), path);
  return apply(s, r, r.ok ? path.trim() : undefined, false);
}

export function renameStep(s: FilesState, from: string, to: string): FilesState {
  const g = gate(s);
  if (g) return g;
  const r = renameFile(shownFiles(s), from, to);
  return apply(s, r, r.ok ? to.trim() : undefined, true);
}

export function deleteStep(s: FilesState, path: string): FilesState {
  const g = gate(s);
  if (g) return g;
  return apply(s, deleteFile(shownFiles(s), path), s.selected === path ? null : undefined, true);
}

export function typeStep(s: FilesState, path: string, text: string): FilesState {
  const g = gate(s);
  if (g) return g;
  return apply(s, setText(shownFiles(s), path, text), undefined, false);
}

/**
 * Clear every file. A clear needs no code right (G8 decision D4), so the gate does not stop it here.
 * The page saves the map at once, and the server decides. CE-3a: the module files stay, because a
 * save must carry them as they are.
 */
export function clearStep(s: FilesState): FilesState {
  if (s.saving) return s;
  const kept = moduleEntries(shownFiles(s));
  const selected = s.selected !== null && Object.prototype.hasOwnProperty.call(kept, s.selected) ? s.selected : null;
  return { ...s, edit: kept, selected, notice: null, rev: s.rev + 1 };
}

/** Drop the edit and show the stored files. In a clash, those are the newer files. */
export function revertStep(s: FilesState): FilesState {
  if (s.clash) return loadedStep(s, s.clash.theirs);
  const selected = s.selected && s.loaded && Object.prototype.hasOwnProperty.call(s.loaded.files, s.selected) ? s.selected : null;
  return { ...s, edit: null, selected, notice: null, rev: s.rev + 1 };
}

export function savingStep(s: FilesState): FilesState {
  return { ...s, saving: true, notice: null };
}

/** What a finished save does to the state. A 409 loads the stored files, so `reloaded` carries them. */
export function savedStep(s: FilesState, r: SaveFilesResult, reloaded: LoadedFiles | null): FilesState {
  switch (r.kind) {
    case "saved": {
      const n = Object.keys(r.loaded.files).length;
      const text = n === 0 ? "Saved. The draft has no files." : `Saved ${n} file${n === 1 ? "" : "s"}.`;
      const next = loadedStep({ ...s, selected: s.selected }, r.loaded, { tone: "info", text });
      return { ...next, rev: s.rev };
    }
    case "stale":
      return reloaded
        ? loadedStep(s, reloaded, { tone: "error", text: FILES_CHANGED })
        : { ...s, saving: false, notice: { tone: "error", text: FILES_CHANGED } };
    case "refused": {
      // The gate closed after the read. The edit stays, and the branch turns read only.
      const loaded = s.loaded ? { ...s.loaded, writable: false, refusal: r.code } : { files: {}, sha: null, writable: false, refusal: r.code };
      // A refused clear leaves no edit behind: the stored files are the truth. CE-3a: a clear keeps
      // the module files, so an edit of module files only is a clear too.
      const edit = s.edit && Object.keys(s.edit).every(isModulePath) ? null : s.edit;
      return { ...s, saving: false, loaded, edit, notice: { tone: "error", text: r.message } };
    }
    case "module_read_only":
      // CE-3a. The server keeps each module. The edit stays, so the member loses no TS edit.
      return { ...s, saving: false, notice: { tone: "error", text: r.message } };
    case "off":
      return { ...s, saving: false, load: s.loaded ? s.load : "off", notice: null };
    default:
      return { ...s, saving: false, notice: { tone: "error", text: r.message } };
  }
}
