/**
 * The layout of the one Studio IDE (ONE-1a, dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`).
 *
 * Interaction: the member opens an app. The Files pane is on the left, the middle shows the App, and
 * Mira is in the shell's dock on the right. A click on a file opens it as a tab after App. Close on a
 * file tab gives the App back. Ctrl+B (Cmd+B on a Mac) or the rail button folds the Files pane, and
 * the browser keeps that fold for this member. A Problems line shows only when a problem exists.
 *
 * Pure, with the storage and the key passed in, so a test reads each rule with no DOM. The page and
 * `useIdeFoldKey.ts` are the two callers.
 */
import { chatKey } from "@/lib/sessions";

/** The id of the App tab. A file tab id is `file:<path>`, so no file path can take this id. */
export const APP_TAB = "app";
const FILE_PREFIX = "file:";

/** The open tabs: the files in the order that the member opened them, and the tab in front. */
export interface IdeTabs {
  files: string[];
  active: string;
}

export interface IdeTabDef {
  id: string;
  label: string;
  icon: string;
}

export const initialTabs = (): IdeTabs => ({ files: [], active: APP_TAB });

export const fileTabId = (path: string): string => `${FILE_PREFIX}${path}`;

/** The file of a tab id, or null for the App tab. */
export function tabFile(id: string): string | null {
  return id.startsWith(FILE_PREFIX) ? id.slice(FILE_PREFIX.length) : null;
}

/** Open a file: a new tab at the end, or the tab that is open already. It comes to the front. */
export function openFile(s: IdeTabs, path: string): IdeTabs {
  const files = s.files.includes(path) ? s.files : [...s.files, path];
  return { files, active: fileTabId(path) };
}

/** Close a file tab. The App comes to the front when the closed tab was in front. */
export function closeFile(s: IdeTabs, path: string): IdeTabs {
  const files = s.files.filter((f) => f !== path);
  return { files, active: s.active === fileTabId(path) ? APP_TAB : s.active };
}

/** Bring a tab to the front. An unknown id gives the App. */
export function showTab(s: IdeTabs, id: string): IdeTabs {
  const f = tabFile(id);
  return { ...s, active: id === APP_TAB || (f !== null && s.files.includes(f)) ? id : APP_TAB };
}

/** Close the tabs of the files that are gone, such as after a rename, a delete or a reload. */
export function keepFiles(s: IdeTabs, existing: readonly string[]): IdeTabs {
  const files = s.files.filter((f) => existing.includes(f));
  if (files.length === s.files.length) return s;
  const f = tabFile(s.active);
  return { files, active: f !== null && !files.includes(f) ? APP_TAB : s.active };
}

/** The tab bar: App first, then one tab for each open file, named by its last segment. */
export function tabList(s: IdeTabs): IdeTabDef[] {
  return [
    { id: APP_TAB, label: "App", icon: "Eye" },
    ...s.files.map((f) => ({ id: fileTabId(f), label: f.split("/").pop() || f, icon: "FileCode" })),
  ];
}

/** The Problems line shows only when a problem exists. */
export const problemsLineShown = (count: number): boolean => count > 0;

/** The Problems line words. */
export const problemsLineText = (count: number): string => (count === 1 ? "1 problem" : `${count} problems`);

// ── The Files fold, kept per member ──

const FOLD_KIND = "studioIde" as const;

const local = (): Storage | undefined => (typeof localStorage === "undefined" ? undefined : localStorage);

/**
 * Is the Files pane open? Open by default. The key is the member's own (`chatKey`), so a second
 * member on the same browser gets the default and not the fold of the first.
 */
export function readFilesOpen(s: Storage | undefined = local(), key: string | null = chatKey(FOLD_KIND)): boolean {
  if (!s || !key) return true;
  try {
    const raw = s.getItem(key);
    if (!raw) return true;
    const p = JSON.parse(raw) as { filesOpen?: unknown };
    return p.filesOpen !== false;
  } catch {
    return true;
  }
}

/** Keep the fold. With no member bound, or with the storage off, the fold lasts this page only. */
export function writeFilesOpen(open: boolean, s: Storage | undefined = local(), key: string | null = chatKey(FOLD_KIND)): void {
  if (!s || !key) return;
  try {
    s.setItem(key, JSON.stringify({ filesOpen: open }));
  } catch {
    /* storage off: the fold lasts this page only */
  }
}

/** The key that folds the Files pane: Ctrl+B, or Cmd+B on a Mac, with no other modifier. */
export function isFoldKey(e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey: boolean }): boolean {
  return (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "b";
}
