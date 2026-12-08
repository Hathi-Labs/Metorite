/**
 * The layout of the one Studio IDE (ONE-1a, dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`).
 *
 * Interaction: the member opens an app. The Files pane is on the left, the middle shows the App, and
 * Mira is in the shell's dock on the right. A click on a file opens it as a tab after App. Close on a
 * file tab gives the App back. A click on the Files branch opens the Files tab, with Add file and
 * Clear all, so a draft with no files can get its first one. The tabs follow the file actions: a new
 * file opens its tab, a rename keeps the tab in its place, and a delete closes it. Ctrl+B (Cmd+B on a Mac) or the rail button folds the Files pane, and
 * the browser keeps that fold for this member. A Problems line shows only when a problem exists.
 *
 * Pure, with the storage and the key passed in, so a test reads each rule with no DOM. The page and
 * `useIdeFoldKey.ts` are the two callers.
 */
import { chatKey } from "@/lib/sessions";

import { partKey, partOfKey, type FormPart, type FormSide } from "./fileForms";

/** The id of the App tab. A file tab id is `file:<path>`, so no file path can take this id. */
export const APP_TAB = "app";
/** The id of the Files tab: the file actions with no file open. No file tab can take this id. */
export const FILES_VIEW = "files";
const FILE_PREFIX = "file:";
/** ONE-4: a form tab id is `form:<kind>:<name>`, such as `form:object:stations`. */
const FORM_PREFIX = "form:";

/**
 * The open tabs: the Files tab when open, the files in the order of opening, and the tab in front.
 * ONE-4: `forms` are the keys of the open form tabs, and `code` the keys of those that show their code.
 */
export interface IdeTabs {
  files: string[];
  active: string;
  filesView?: boolean;
  forms?: string[];
  code?: string[];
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

export const formTabId = (p: FormPart): string => `${FORM_PREFIX}${partKey(p)}`;

/** The part of a form tab id, or null for each other tab. A file tab is never a form, so a TSX file opens in code only. */
export function tabForm(id: string): FormPart | null {
  return id.startsWith(FORM_PREFIX) ? partOfKey(id.slice(FORM_PREFIX.length)) : null;
}

/** Open a part as a form tab, or bring its tab to the front. A new tab shows the form (Visual). */
export function openForm(s: IdeTabs, p: FormPart): IdeTabs {
  const key = partKey(p);
  const forms = s.forms ?? [];
  return { ...s, forms: forms.includes(key) ? forms : [...forms, key], active: formTabId(p) };
}

/** The side of the switch that a form tab shows. */
export const formSide = (s: IdeTabs, p: FormPart): FormSide => ((s.code ?? []).includes(partKey(p)) ? "code" : "visual");

/** Set the side of the switch of one form tab. */
export function setFormSide(s: IdeTabs, p: FormPart, side: FormSide): IdeTabs {
  const key = partKey(p);
  const code = (s.code ?? []).filter((k) => k !== key);
  return { ...s, code: side === "code" ? [...code, key] : code };
}

/** The tabs with no Files branch: the file tabs and the Files tab go, and the form tabs stay. */
export function dropFiles(s: IdeTabs): IdeTabs {
  if (s.files.length === 0 && !s.filesView && (s.active === APP_TAB || tabForm(s.active) !== null)) return s;
  return { ...s, files: [], filesView: false, active: tabForm(s.active) !== null ? s.active : APP_TAB };
}

/** Close the form tabs of the parts that the draft no longer holds, such as after a delete or a reload. */
export function keepForms(s: IdeTabs, existing: readonly string[]): IdeTabs {
  const forms = (s.forms ?? []).filter((k) => existing.includes(k));
  if (forms.length === (s.forms ?? []).length) return s;
  const f = tabForm(s.active);
  const code = (s.code ?? []).filter((k) => forms.includes(k));
  return { ...s, forms, code, active: f !== null && !forms.includes(partKey(f)) ? APP_TAB : s.active };
}

/** Open a file: a new tab at the end, or the tab that is open already. It comes to the front. */
export function openFile(s: IdeTabs, path: string): IdeTabs {
  const files = s.files.includes(path) ? s.files : [...s.files, path];
  return { ...s, files, active: fileTabId(path) };
}

/** Open the Files tab, or bring it to the front. */
export function openFilesView(s: IdeTabs): IdeTabs {
  return { ...s, filesView: true, active: FILES_VIEW };
}

/** Close a tab: the Files tab or a file tab. The App comes to the front when the closed tab was in front. */
export function closeTab(s: IdeTabs, id: string): IdeTabs {
  if (id === FILES_VIEW) return { ...s, filesView: false, active: s.active === FILES_VIEW ? APP_TAB : s.active };
  const part = tabForm(id);
  if (part !== null) {
    const key = partKey(part);
    return { ...s, forms: (s.forms ?? []).filter((k) => k !== key), code: (s.code ?? []).filter((k) => k !== key), active: s.active === id ? APP_TAB : s.active };
  }
  const f = tabFile(id);
  return f === null ? s : closeFile(s, f);
}

/** Close a file tab. The App comes to the front when the closed tab was in front. */
export function closeFile(s: IdeTabs, path: string): IdeTabs {
  const files = s.files.filter((f) => f !== path);
  return { ...s, files, active: s.active === fileTabId(path) ? APP_TAB : s.active };
}

/** Bring a tab to the front. An unknown id gives the App. */
export function showTab(s: IdeTabs, id: string): IdeTabs {
  const f = tabFile(id);
  const part = tabForm(id);
  const known = id === APP_TAB || (id === FILES_VIEW && s.filesView === true) || (f !== null && s.files.includes(f))
    || (part !== null && (s.forms ?? []).includes(partKey(part)));
  return { ...s, active: known ? id : APP_TAB };
}

/**
 * The tabs follow a change of the picked file that a file action made (`draftFilesState.ts`).
 * `prev` and `next` are the picked file before and after, and `existing` the paths after.
 * A new pick opens its tab and brings it to the front. A rename (the old path is gone, the new one
 * has no tab) puts the new path in the place of the old tab. A delete (no pick, and the old path is
 * gone) closes the tab, and the App comes to the front.
 */
export function followSelected(s: IdeTabs, prev: string | null, next: string | null, existing: readonly string[]): IdeTabs {
  if (next === prev) return s;
  const prevGone = prev !== null && !existing.includes(prev) && s.files.includes(prev);
  if (next === null) return prevGone ? closeFile(s, prev as string) : s;
  if (prevGone && !s.files.includes(next)) {
    return { ...s, files: s.files.map((f) => (f === prev ? next : f)), active: fileTabId(next) };
  }
  return openFile(s, next);
}

/** Close the tabs of the files that are gone, such as after a rename, a delete or a reload. */
export function keepFiles(s: IdeTabs, existing: readonly string[]): IdeTabs {
  const files = s.files.filter((f) => existing.includes(f));
  if (files.length === s.files.length) return s;
  const f = tabFile(s.active);
  return { ...s, files, active: f !== null && !files.includes(f) ? APP_TAB : s.active };
}

const FORM_ICON: Record<string, string> = { object: "Table", view: "LayoutGrid", page: "FileText" };

/**
 * The tab bar: App first, then the Files tab when open, then one tab for each open form, named by its
 * part, then one tab for each open file, named by its last segment.
 */
export function tabList(s: IdeTabs): IdeTabDef[] {
  return [
    { id: APP_TAB, label: "App", icon: "Eye" },
    ...(s.filesView ? [{ id: FILES_VIEW, label: "Files", icon: "FolderOpen" }] : []),
    ...(s.forms ?? []).flatMap((k) => {
      const p = partOfKey(k);
      return p ? [{ id: formTabId(p), label: p.name, icon: FORM_ICON[p.kind] }] : [];
    }),
    ...s.files.map((f) => ({ id: fileTabId(f), label: f.split("/").pop() || f, icon: "FileCode" })),
  ];
}

/** The Problems line shows only when a problem exists. */
export const problemsLineShown = (count: number): boolean => count > 0;

/** The Problems line words. */
export const problemsLineText = (count: number): string => (count === 1 ? "1 problem" : `${count} problems`);

// ── The phone: a two-view switch, Chat and App (ONE-1b) ──

/** The two views of the phone IDE. Chat is the shell's full sheet, and the IDE mounts no panel for it. */
export type PhoneView = "chat" | "app";

/** The switch. `sheetSeen` is true once the sheet was on screen, so a sheet that is not open yet is not a close. */
export interface PhoneIde {
  view: PhoneView;
  sheetSeen: boolean;
}

/** The first view is Chat, as in the Workshop. */
export const initialPhone = (): PhoneIde => ({ view: "chat", sheetSeen: false });

/**
 * The first view from the sheet of that moment. A sheet on the strip gives the App. A closed sheet
 * opens in full, so it gives Chat, and so does a sheet that is full already.
 */
export const phoneStart = (sheet: { open: boolean; mode: string }): PhoneIde =>
  sheet.open && sheet.mode !== "full" ? { view: "app", sheetSeen: false } : initialPhone();

export const PHONE_VIEWS = [
  { id: "chat", label: "Chat", icon: "MessageSquare" },
  { id: "app", label: "App", icon: "PanelsTopLeft" },
];

/** The switch to one view. An unknown id keeps the state. */
export function setPhoneView(s: PhoneIde, id: string): PhoneIde {
  return id === "chat" || id === "app" ? { ...s, view: id } : s;
}

/** A file pick or an Explorer pick shows the App. */
export const phonePick = (s: PhoneIde): PhoneIde => (s.view === "app" ? s : { ...s, view: "app" });

/**
 * Follow the shell sheet. `shown` is true while the sheet is open in its full form. A sheet that
 * the member closed or dropped to the strip, with Chat in front, gives the App back.
 */
export function followSheet(s: PhoneIde, shown: boolean): PhoneIde {
  if (shown) return s.sheetSeen ? s : { ...s, sheetSeen: true };
  if (!s.sheetSeen) return s;
  return { view: s.view === "chat" ? "app" : s.view, sheetSeen: false };
}

/** The sub-tabs of the App view: the Explorer and the editor always, Problems only with a problem. */
export function phoneAppTabs<T extends { id: string }>(tabs: readonly T[], problemCount: number): T[] {
  return tabs.filter((t) => t.id !== "problems" || problemsLineShown(problemCount));
}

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
