"use client";

/**
 * The hook of the Files branch (G8c). The state steps are in `draftFilesState.ts` and the two calls
 * are in `draftFiles.ts`. This file wires them to React and to the leave guard. It holds no credential
 * and no secret: the state is paths, texts, one hash and one notice.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { filesBranchShown, loadFiles, saveFiles, type FilesMap } from "./draftFiles";
import { createFilesIo } from "./draftFilesIo";
import {
  FILES_START, addStep, clearStep, deleteStep, isDirty, readOnlyNotice, refusalOf, renameStep, revertStep, selectStep,
  shownFiles, typeStep, type FilesNotice, type FilesState,
} from "./draftFilesState";
import { useLeaveGuard } from "./useLeaveGuard";

export interface DraftFiles {
  state: FilesState;
  /** The files that the page draws. */
  files: FilesMap;
  dirty: boolean;
  /** The Explorer shows the Files branch. */
  branch: boolean;
  /** The plain sentence of the code-right refusal, or null when the member may write. */
  readOnly: string | null;
  /** Text, add and rename are off: read only, or a save is in flight. */
  locked: boolean;
  notice: FilesNotice | null;
  select: (path: string | null) => void;
  /** True when the edit passed the checks. A refusal puts its sentence in `notice` and returns false. */
  add: (path: string) => boolean;
  rename: (path: string, to: string) => boolean;
  remove: (path: string) => void;
  type: (path: string, text: string) => void;
  save: () => void;
  revert: () => void;
  /** Clear every file and save the empty map. Works without the code right. */
  clear: () => void;
  reload: () => void;
  /** STU-CF-R2: read again in silence. It gives the stored files, or null when the read failed or is old. */
  refresh: () => Promise<FilesMap | null>;
  /** STU-CF-R2: hear each save of the member, with the stored files before and after it. */
  onOwnSave: (fn: OwnSave) => () => void;
}

export type OwnSave = (was: FilesMap, now: FilesMap) => void;

/**
 * `enabled` is the build-time flag `NEXT_PUBLIC_STUDIO_FILES`, read by the page. Off, the hook makes no
 * call and the branch never shows. The hook still runs, because a hook cannot be skipped.
 */
export function useDraftFiles(pkg: string, enabled: boolean): DraftFiles {
  const [state, setState] = useState<FilesState>(FILES_START);
  const ref = useRef(state);
  const put = useCallback((next: FilesState) => { ref.current = next; setState(next); }, []);
  const step = useCallback((fn: (s: FilesState) => FilesState) => put(fn(ref.current)), [put]);
  const skip = useRef(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  // STU-CF-R2: who wants to know that the member saved (the marks of Mira's turn).
  const savers = useRef(new Set<OwnSave>());
  const onOwnSave = useCallback((fn: OwnSave) => {
    savers.current.add(fn);
    return () => { savers.current.delete(fn); };
  }, []);

  // The reads and the saves, in order, so an old answer changes nothing (`draftFilesIo.ts`).
  const io = useMemo(() => createFilesIo({
    load: () => loadFiles(pkg),
    save: (files, basedOn) => saveFiles(pkg, files, basedOn),
    get: () => ref.current,
    put,
    alive: () => alive.current,
    saved: (was, now) => { for (const fn of savers.current) fn(was, now); },
  }), [pkg, put]);
  const { read, commit } = io;

  useEffect(() => { if (enabled) void read(null); }, [enabled, read]);

  const refresh = useCallback(async () => (enabled ? io.refresh() : null), [enabled, io]);

  const dirty = isDirty(state);
  useLeaveGuard(dirty, skip);

  return useMemo<DraftFiles>(() => ({
    state,
    files: shownFiles(state),
    dirty,
    branch: enabled && filesBranchShown(state.loaded),
    readOnly: readOnlyNotice(state),
    locked: state.saving || refusalOf(state) !== null,
    notice: state.notice,
    select: (path) => step((s) => selectStep(s, path)),
    add: (path) => { step((s) => addStep(s, path)); return ref.current.notice?.tone !== "error"; },
    rename: (path, to) => { step((s) => renameStep(s, path, to)); return ref.current.notice?.tone !== "error"; },
    remove: (path) => step((s) => deleteStep(s, path)),
    type: (path, text) => step((s) => typeStep(s, path, text)),
    save: () => { void commit(); },
    revert: () => step(revertStep),
    clear: () => { step(clearStep); void commit(); },
    reload: () => { void read(null); },
    refresh,
    onOwnSave,
  }), [enabled, state, dirty, step, commit, read, refresh, onOwnSave]);
}
