/**
 * The keyboard rules of a popover panel that holds the focus (task 4909).
 *
 * `AnchoredPanel` portals its content to the end of `<body>`. So in the tab
 * order the content comes after every control of the page, not after its
 * trigger. Tab from the CRM's "Board options" button went to "Export" and
 * never reached a toggle in the panel.
 *
 * A panel that sets `containFocus` follows these rules:
 *
 * 1. On open, the focus moves to the first tab stop in the panel, or to the
 *    panel itself when it has none. A caller that already put the focus in
 *    the panel (an `autoFocus` field) keeps it there.
 * 2. Tab and Shift+Tab move through the tab stops of the panel, and wrap at
 *    each end. The focus does not leave the panel while it is open.
 * 3. When the panel closes, the focus goes back to the element that had it
 *    when the panel opened (the trigger). It goes back only when the focus is
 *    in the panel or lost to `<body>`. A click outside, or a dialog that
 *    the panel opened, keeps the focus that it took.
 *
 * Escape stays with the caller, which closes the panel (`useDismiss`). Rule 3
 * then gives the focus back.
 *
 * The functions take small interfaces, not DOM types, so a test with no DOM
 * can drive them (`vitest` runs in node here).
 */

/** The elements that can take the focus from the Tab key. */
export const TAB_STOP_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  'input:not([disabled]):not([type="hidden"])',
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
  '[contenteditable="true"]',
].join(", ");

/** What the rules need to know of an element. */
export interface FocusTarget {
  tabIndex: number;
  focus(options?: { preventScroll?: boolean }): void;
  getClientRects(): { length: number };
}

/** What the rules need to know of the panel. */
export interface FocusRoot extends FocusTarget {
  querySelectorAll(selector: string): ArrayLike<FocusTarget>;
  contains(node: unknown): boolean;
}

/** The tab stops of the panel, in document order. A hidden one is not a stop. */
export function tabStops(root: FocusRoot): FocusTarget[] {
  return Array.from(root.querySelectorAll(TAB_STOP_SELECTOR)).filter(
    (el) => el.tabIndex >= 0 && el.getClientRects().length > 0,
  );
}

/**
 * The index of the next tab stop, from the index `at` of the focused one.
 * `at` is -1 when the focus is on the panel itself. The ends wrap. With no
 * stop, the result is -1, and the focus stays where it is.
 */
export function nextTabStop(count: number, at: number, back: boolean): number {
  if (count <= 0) return -1;
  if (at < 0 || at >= count) return back ? count - 1 : 0;
  return back ? (at - 1 + count) % count : (at + 1) % count;
}

/** Rule 1: what to focus when the panel opens, or null to leave the focus. */
export function openFocus(root: FocusRoot, active: unknown): FocusTarget | null {
  if (active && root.contains(active)) return null;
  return tabStops(root)[0] ?? root;
}

/**
 * Rule 2: handle a key in the panel. Returns true when it moved the focus,
 * and then the caller stops the browser's own Tab.
 */
export function trapTab(
  key: { key: string; shiftKey: boolean; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean },
  root: FocusRoot,
  active: unknown,
): boolean {
  if (key.key !== "Tab" || key.altKey || key.ctrlKey || key.metaKey) return false;
  const stops = tabStops(root);
  const to = nextTabStop(stops.length, stops.indexOf(active as FocusTarget), key.shiftKey);
  // No stop: keep the focus on the panel, and do not let it leave.
  if (to >= 0) stops[to].focus();
  return true;
}

/**
 * Rule 3: where the focus goes when the panel closes, or null to leave it.
 * `lost` is true when the focus is on `<body>` or in the panel.
 */
export function closeFocus<T extends { isConnected: boolean }>(
  opener: T | null,
  lost: boolean,
): T | null {
  if (!opener || !opener.isConnected || !lost) return null;
  return opener;
}
