// ── `j` and `k` on the record page (WS-53 CRM-X4 item 5) ──────────────────
//
// Pure, so the runner (no DOM) can test every rule. `RecordSheet.tsx` listens
// for the keys and draws "3 of 50" and the two arrows. `page.tsx` hands it the
// order of the list that the member came from, or null.
//
// Spec: project-docs/specs/crm_platform.md section 19.8 item 5.
//
// ⚠️ A record opened from a link, from Cmd-K or from a related list has no
// list behind it. The page passes null, and then the keys do nothing.

import { isTypingTarget } from "@/lib/keyboard";

/**
 * The id one step from `id` in `ids`. Null at either end, and for an id that
 * the list does not hold, so the key does nothing there.
 */
export function neighbour(ids: readonly string[], id: string, step: 1 | -1): string | null {
  const at = ids.indexOf(id);
  if (at < 0) return null;
  return ids[at + step] ?? null;
}

/** "3 of 50", or null for an id that the list does not hold. */
export function navLabel(ids: readonly string[], id: string): string | null {
  const at = ids.indexOf(id);
  return at < 0 ? null : `${at + 1} of ${ids.length}`;
}

/** The parts of a `KeyboardEvent` that the step reads. */
export type NavKeyEvent = {
  key: string;
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  /** The element that has focus. A DOM event passes its `EventTarget`. */
  target: unknown;
};

/**
 * The attribute on the body of the record page. `navStep` reads it to tell the
 * record sheet's own dialog from a dialog over it.
 */
export const RECORD_PAGE_ATTR = "data-crm-record-page";

/** The DOM methods `onOtherWidget` reads. A target without them is no widget. */
type Ancestry = {
  closest?: (selector: string) => { querySelector?: (selector: string) => unknown } | null;
};

/** A control whose keys are its own: a combobox, or one with its popup open. */
const WIDGET = '[role="combobox"], [aria-expanded="true"], [role="listbox"], [role="menu"]';
const DIALOG = '[role="dialog"], [role="alertdialog"]';

/**
 * Does the focus sit on a widget that owns its keys (review P1)?
 *
 * The status pill is a combobox, and its menu handles only the arrows, Home,
 * End, Enter and Space. Without this rule a `j` on the pill also stepped the
 * record, and the open menu lost the record it was for. A dialog that is not
 * the record sheet (the convert or the move dialog, a confirm) owns its keys
 * too. The sheet's own dialog holds the record page, so it does not count.
 */
function onOtherWidget(target: unknown): boolean {
  const node = target as Ancestry | null;
  if (!node || typeof node.closest !== "function") return false;
  if (node.closest(WIDGET)) return true;
  const dialog = node.closest(DIALOG);
  if (!dialog) return false;
  const holdsPage =
    typeof dialog.querySelector === "function" && Boolean(dialog.querySelector(`[${RECORD_PAGE_ATTR}]`));
  return !holdsPage;
}

/**
 * The step a key asks for: `j` is the next record and `k` the one before.
 *
 * ⚠️ No modifier may be down. Cmd-K and Ctrl+K belong to the shell's command
 * bar (AGENTS.md rule 10), and `src/lib/shell/seams.test.ts` fails on an app
 * handler that reads `k` beside a modifier that is not negated. A key typed
 * into a field is text, never a step, and a key on another widget is that
 * widget's key (`onOtherWidget`).
 */
export function navStep(e: NavKeyEvent): 1 | -1 | null {
  const typing = isTypingTarget(e.target as Parameters<typeof isTypingTarget>[0]);
  const widget = onOtherWidget(e.target);
  if (!e.metaKey && !e.ctrlKey && !e.altKey && !typing && !widget) {
    if (e.key === "j") return 1;
    if (e.key === "k") return -1;
  }
  return null;
}

// ── The row cursor of a list (WS-53 CRM-X9, task 4601) ────────────────────
//
// `j` and `k` move a cursor through the rows of a CRM list, Enter opens the
// record under it, and `?` shows the shortcuts. `RecordList.tsx` listens, so
// the four entity lists and each module list (`ModuleList.tsx`) get the keys.
// Spec: crm_platform.md sections 19.2 and 21.3.
//
// ⚠️ While a record is open, the record sheet owns `j` and `k` (`navStep`
// above), and the list listens for nothing.

/** What a key asks the list to do. */
export type ListKey = "next" | "prev" | "open" | "help";

/** The parts of a `KeyboardEvent` that `listKey` reads. */
export type ListKeyEvent = NavKeyEvent & {
  shiftKey: boolean;
  /** True while an IME composes a character. */
  isComposing?: boolean;
  /** True when another handler already used the key. */
  defaultPrevented?: boolean;
  /** 229 while an IME composes, on browsers that do not set `isComposing`. */
  keyCode?: number;
};

/**
 * An open overlay stops the keys: a dialog (the `?` sheet too), a menu, an
 * open select, or a popover. `RecordList` asks the document for it.
 */
export const LIST_OVERLAY = '[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"]';

/** The attribute on the open control of each row. Its value is the record id. */
export const LIST_ROW_ATTR = "data-crm-row";

/** The tags and roles whose Enter is their own: a click on the control. */
const CONTROL_TAGS = new Set(["button", "a", "summary"]);
const CONTROL_ROLES = new Set(["button", "link", "checkbox", "switch", "tab", "radio", "menuitem", "option"]);

function onControl(target: unknown): boolean {
  const node = target as { tagName?: string; getAttribute?: (name: string) => string | null } | null;
  if (!node) return false;
  if (CONTROL_TAGS.has((node.tagName ?? "").toLowerCase())) return true;
  return CONTROL_ROLES.has(node.getAttribute?.("role") ?? "");
}

/**
 * The action a key asks for in a list, or null.
 *
 * ⚠️ Ctrl, Meta and Alt stop every key, so Cmd-K stays the shell's (AGENTS.md
 * rule 10). Shift may be down for `?` only. A key typed into a field is text,
 * a key on another widget is that widget's key, and an IME key is part of a
 * character. Enter on a button or a link is that control's click, so a row's
 * own button still opens its own row.
 */
export function listKey(e: ListKeyEvent, overlayOpen: boolean): ListKey | null {
  if (e.metaKey || e.ctrlKey || e.altKey) return null;
  if (e.isComposing === true || e.keyCode === 229) return null;
  if (overlayOpen || e.defaultPrevented === true) return null;
  if (isTypingTarget(e.target as Parameters<typeof isTypingTarget>[0])) return null;
  if (onOtherWidget(e.target)) return null;
  if (e.key === "?") return "help";
  if (e.shiftKey) return null;
  if (e.key === "j") return "next";
  if (e.key === "k") return "prev";
  if (e.key === "Enter" && !onControl(e.target)) return "open";
  return null;
}

/**
 * Does a list listen for its keys? Not while a record card is open, of its own
 * kind (`selectedId`) or of the other kind: a lookup link on a module record
 * opens a core card beside the module list, and the reverse is possible too.
 */
export function listListens(selectedId: string | null, otherCardOpen: boolean): boolean {
  return selectedId === null && !otherCardOpen;
}

/**
 * The `?` sheet of one list. A module record answers to no `j` or `k`, so its
 * list shows no "Record" section.
 */
export function listShortcuts(recordKeys: boolean) {
  return recordKeys ? CRM_SHORTCUTS : CRM_SHORTCUTS.filter((s) => s.section !== "Record");
}

/**
 * The cursor one step from `cursor`. With no cursor, or a cursor on a row
 * that left the screen, the first row. It stops at each end. An empty list
 * has no cursor.
 */
export function moveCursor(ids: readonly string[], cursor: string | null, step: 1 | -1): string | null {
  if (ids.length === 0) return null;
  const at = cursor === null ? -1 : ids.indexOf(cursor);
  if (at < 0) return ids[0];
  return ids[Math.min(ids.length - 1, Math.max(0, at + step))];
}

/**
 * The cursor after the rows change: a filter, a sort, "Load more" or an
 * empty list. A row that is still on screen keeps it. A row that left drops it.
 */
export function keepCursor(ids: readonly string[], cursor: string | null): string | null {
  return cursor !== null && ids.includes(cursor) ? cursor : null;
}

/** One row of the `?` sheet. The shape of `ShortcutSheetSection` rows. */
type ShortcutLine = { label: string; keys: string; icon: string };

/** The `?` sheet of a CRM list. Each key here is one that the CRM answers to. */
export const CRM_SHORTCUTS: ReadonlyArray<{ section: string; rows: readonly ShortcutLine[] }> = [
  {
    section: "List",
    rows: [
      { label: "Next row", keys: "j", icon: "ArrowDown" },
      { label: "Row before", keys: "k", icon: "ArrowUp" },
      { label: "Open the record", keys: "Enter", icon: "CornerDownLeft" },
      { label: "Show the shortcuts", keys: "?", icon: "Keyboard" },
    ],
  },
  {
    section: "Record",
    rows: [
      { label: "Next record in the list", keys: "j", icon: "ArrowDown" },
      { label: "Record before in the list", keys: "k", icon: "ArrowUp" },
      { label: "Close the record", keys: "Esc", icon: "X" },
    ],
  },
];
