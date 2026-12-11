"use client";

/**
 * One roving-tabindex list (aroh_look.md §6a, decision 23).
 *
 * A list of rows is ONE Tab stop. The arrow keys move the focus between the
 * rows, Home and End go to the ends, and Tab leaves the list. The Tab stop
 * is the active row until the member moves. After that it is the row that
 * had the focus last, so Shift+Tab comes back to the same row. When the
 * active row changes, the Tab stop is the new active row again.
 *
 * It is one helper for each such list: the Aroh sidebar (10d) and the list
 * of the Settings area (10g). It reads no brand. The caller decides where the
 * list is drawn.
 *
 * How a list uses it:
 *   const rove = useRovingFocus({ count, preferred, selector });
 *   <nav onKeyDown={rove.onKeyDown} onFocus={rove.onFocus}>
 *     ... each row: tabIndex={rove.tabIndexOf(i)}
 * `selector` names the element of each row that takes the focus, in the
 * order of the screen. `i` is the place of the row in that order.
 *
 * Fence: `settingsArea.test.ts` ("one roving-tabindex list").
 */
import { useCallback, useEffect, useState } from "react";

/**
 * Where a key moves the focus. `at` is the place of the focused row. It
 * returns the next place, or `null` for any other key and for a row that is
 * not in the list. The ends hold, and the focus does not wrap. Tab gives
 * `null`, so the browser moves the focus out of the list.
 */
export function roveStep(key: string, at: number, count: number): number | null {
  if (count <= 0 || at < 0 || at >= count) return null;
  if (key === "ArrowDown") return Math.min(at + 1, count - 1);
  if (key === "ArrowUp") return Math.max(at - 1, 0);
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

/**
 * The one row that Tab reaches. `moved` is the row that had the focus last,
 * and `preferred` is the active row. A place outside the list does not count,
 * and the first row is the last choice. An empty list has no stop (-1).
 */
export function roveStop(count: number, preferred: number | null, moved: number | null): number {
  if (count <= 0) return -1;
  const inList = (n: number | null): n is number => n !== null && n >= 0 && n < count;
  if (inList(moved)) return moved;
  if (inList(preferred)) return preferred;
  return 0;
}

/** The parts of a key press that the list reads. */
export interface RoveKey {
  key: string;
  altKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
}

/**
 * The whole key rule of a list. `at` is the place of the element that sent
 * the key among the rows, and -1 when it is not a row. A key with a modifier
 * belongs to the browser or to the shell, so it gives `null`. A key from a
 * field or a menu inside the list gives `null` too, and keeps its own effect.
 */
export function roveKey(event: RoveKey, at: number, count: number): number | null {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return null;
  return roveStep(event.key, at, count);
}

/**
 * The row that had the focus last, with the active row of that moment. It
 * counts only while the active row is the same. So after the member opens
 * another page, the Tab stop is the open row again.
 */
export interface RoveMoved {
  at: number;
  preferred: number | null;
}

export function roveMoved(moved: RoveMoved | null, preferred: number | null): number | null {
  return moved !== null && moved.preferred === preferred ? moved.at : null;
}

export interface RovingFocus {
  /** 0 for the one Tab stop, and -1 for each other row. */
  tabIndexOf: (index: number) => 0 | -1;
  /** For the element that holds the rows. */
  onKeyDown: (event: React.KeyboardEvent<HTMLElement>) => void;
  /** For the element that holds the rows: it records the row with the focus. */
  onFocus: (event: React.FocusEvent<HTMLElement>) => void;
}

/** The rows of the list that are on screen, in the order of the screen. */
function rowsOf(list: HTMLElement, selector: string): HTMLElement[] {
  return [...list.querySelectorAll<HTMLElement>(selector)].filter(
    (row) => row.getClientRects().length > 0,
  );
}

export function useRovingFocus(opts: {
  /** The number of rows. */
  count: number;
  /** The place of the active row, or `null` when no row is active. */
  preferred: number | null;
  /** Names the element of each row that takes the focus. */
  selector: string;
}): RovingFocus {
  const { count, preferred, selector } = opts;
  const [moved, setMoved] = useState<RoveMoved | null>(null);
  const stop = roveStop(count, preferred, roveMoved(moved, preferred));

  const onKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLElement>) => {
      const from = event.target as HTMLElement;
      const rows = rowsOf(event.currentTarget, selector);
      // `indexOf` gives -1 for an element that is not a row.
      const next = roveKey(event, rows.indexOf(from), rows.length);
      if (next === null) return;
      event.preventDefault();
      rows[next].focus();
    },
    [selector],
  );

  const onFocus = useCallback(
    (event: React.FocusEvent<HTMLElement>) => {
      const at = rowsOf(event.currentTarget, selector).indexOf(event.target as HTMLElement);
      if (at >= 0) setMoved((was) => (was?.at === at && was.preferred === preferred ? was : { at, preferred }));
    },
    [selector, preferred],
  );

  return { tabIndexOf: (index) => (index === stop ? 0 : -1), onKeyDown, onFocus };
}

/**
 * The same list for rows that no one component draws (AROH-10d): the Aroh
 * sidebar, whose rows come from several parts, so no row knows its place.
 * It gives back a ref for the element that holds the rows. It then keeps
 * `tabindex` on each row itself: 0 on the one Tab stop of `roveStop`, and -1
 * on each other row. The keys are those of `roveKey`. The active row is the
 * row with `aria-current="page"`.
 *
 * With `on` false it does nothing, and the rows keep the tab order of the
 * document. Fence: `arohShell.test.ts` ("one roving-tabindex list").
 */
export function useRovingRows(selector: string, on: boolean): (list: HTMLElement | null) => void {
  const [list, setList] = useState<HTMLElement | null>(null);

  useEffect(() => {
    if (!on || !list) return;
    // The row that had the focus last, with the active row of that moment.
    let moved: { row: HTMLElement; preferred: number | null } | null = null;

    const activeOf = (rows: HTMLElement[]): number | null => {
      const at = rows.findIndex((row) => row.getAttribute("aria-current") === "page");
      return at < 0 ? null : at;
    };

    const sync = () => {
      const rows = rowsOf(list, selector);
      const preferred = activeOf(rows);
      const last = moved ? roveMoved({ at: rows.indexOf(moved.row), preferred: moved.preferred }, preferred) : null;
      const stop = roveStop(rows.length, preferred, last);
      const stopRow = stop < 0 ? null : rows[stop];
      // Each match, also a row that is not on screen now: when the CSS shows
      // it later, it must not be a second Tab stop.
      for (const row of list.querySelectorAll<HTMLElement>(selector)) {
        const want = row === stopRow ? "0" : "-1";
        if (row.getAttribute("tabindex") !== want) row.setAttribute("tabindex", want);
      }
    };

    const onKeyDown = (event: KeyboardEvent) => {
      const from = event.target as HTMLElement;
      const rows = rowsOf(list, selector);
      const next = roveKey(event, from.matches?.(selector) ? rows.indexOf(from) : -1, rows.length);
      if (next === null) return;
      event.preventDefault();
      rows[next].focus();
    };

    const onFocusIn = (event: FocusEvent) => {
      const from = event.target as HTMLElement;
      if (!from.matches?.(selector)) return;
      moved = { row: from, preferred: activeOf(rowsOf(list, selector)) };
      sync();
    };

    sync();
    // A row can arrive, leave or become the active row after the first paint.
    const watch = new MutationObserver(sync);
    watch.observe(list, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-current"] });
    list.addEventListener("keydown", onKeyDown);
    list.addEventListener("focusin", onFocusIn);
    return () => {
      watch.disconnect();
      list.removeEventListener("keydown", onKeyDown);
      list.removeEventListener("focusin", onFocusIn);
    };
  }, [list, on, selector]);

  // With `on` false the ref keeps no element, so the caller draws once.
  return useCallback((next: HTMLElement | null) => setList(on ? next : null), [on]);
}
