/**
 * The reads and the saves of the draft files, in order (STU-CF-R2, task 5548). No React: the hook
 * (`useDraftFiles.ts`) gives the two calls of `draftFiles.ts` and the state, so a test gives its own
 * and can answer them in any order. The steps of the state are in `draftFilesState.ts`.
 *
 * The one rule here: an answer that is OLD changes nothing. A slow read that started before a save
 * must not put the old text back, because the next save would then be refused and drop the new edit.
 */
import type { FilesMap, LoadResult, SaveFilesResult } from "./draftFiles";
import {
  loadFailedStep, loadedStep, readingStep, refreshedStep, savedStep, savingStep, type FilesNotice, type FilesState,
} from "./draftFilesState";

/**
 * Which answer may still change the page. Each call gives a function for the moment the answer
 * arrives: it is true when the answer is not old.
 */
export function createReadOrder(): { firm: () => () => boolean; quiet: () => () => boolean } {
  let issued = 0;
  let floor = 0;
  let newest = 0;
  return {
    // A save, or a read that the member asked for. Each read that started before it is old.
    firm: () => {
      const n = ++issued;
      newest = n;
      floor = n;
      return () => {
        if (n !== newest) return false;
        floor = issued;
        return true;
      };
    },
    // A quiet read. It is old after a save, a firm read or a newer read that landed.
    quiet: () => {
      const n = ++issued;
      return () => {
        if (n <= floor) return false;
        floor = n;
        return true;
      };
    },
  };
}

export interface FilesIoParts {
  load: () => Promise<LoadResult>;
  save: (files: FilesMap, basedOn: string | null) => Promise<SaveFilesResult>;
  get: () => FilesState;
  put: (next: FilesState) => void;
  /** False after the page left. */
  alive: () => boolean;
  /** A save of the member landed: the stored files before it, and after it. */
  saved: (was: FilesMap, now: FilesMap) => void;
}

export interface FilesIo {
  /** Read, and drop the edit. A failure says so. */
  read: (notice: FilesNotice | null) => Promise<void>;
  /** Read in silence. It gives the stored files, or null when the read failed or is old. */
  refresh: () => Promise<FilesMap | null>;
  /** Save the working copy. */
  commit: () => Promise<void>;
}

export function createFilesIo(p: FilesIoParts): FilesIo {
  const order = createReadOrder();
  return {
    async read(notice) {
      p.put(readingStep(p.get()));
      const land = order.firm();
      const r = await p.load();
      if (!p.alive() || !land()) return;
      if (r.kind === "ok") p.put(loadedStep(p.get(), r.loaded, notice));
      else p.put(loadFailedStep(p.get(), r.kind === "off", r.kind === "failed" ? r.message : ""));
    },

    async refresh() {
      const land = order.quiet();
      const r = await p.load();
      if (!p.alive() || r.kind !== "ok" || !land()) return null;
      p.put(refreshedStep(p.get(), r.loaded));
      return r.loaded.files;
    },

    async commit() {
      const s = p.get();
      if (s.saving || s.edit === null) return;
      const sent = s.edit;
      const was = s.loaded?.files ?? {};
      order.firm();
      p.put(savingStep(s));
      const r = await p.save(sent, s.loaded?.sha ?? null);
      if (!p.alive()) return;
      // The stored files are newer. Load them, say so, and keep nothing silently.
      const again = r.kind === "stale" ? await p.load() : null;
      if (!p.alive()) return;
      // The end of a save is firm too: a read that started during it may hold the old text.
      order.firm();
      p.put(savedStep(p.get(), r, again?.kind === "ok" ? again.loaded : null));
      if (r.kind === "saved") p.saved(was, r.loaded.files);
    },
  };
}
