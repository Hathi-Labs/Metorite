/**
 * Where the focus goes after "Put in a milestone" (WS-39 EM-3). The control
 * that opened the dialog is gone by then: a menu closed, or the row moved. So
 * the page holds the row and its neighbours, and gives the focus back to the
 * first of them that is on screen.
 *
 * A row or a card carries `data-task-row="<task id>"`.
 */

/** The parts of an element that this file reads. */
export interface RowNode {
  getAttribute(name: string): string | null;
  querySelector(selector: string): RowNode | null;
  querySelectorAll(selector: string): ArrayLike<RowNode>;
  parentElement: RowNode | null;
  matches(selector: string): boolean;
  setAttribute(name: string, value: string): void;
  focus(options?: { preventScroll?: boolean }): void;
  isConnected: boolean;
}

export interface ReturnTo {
  /** The row, then the next one, then the one before it. */
  ids: string[];
  /** The list that held the row. */
  list: RowNode | null;
  /** A fixed control to go back to, in place of a row. */
  selector?: string;
}

/** The open task card: the focus goes back to its menu button. */
export const CARD_PLACE: ReturnTo = { ids: [], list: null, selector: 'button[aria-label="More for this task"]' };

const ROW = "[data-task-row]";
const FOCUSABLE = "[tabindex], a[href], button:not([disabled])";
const rowOf = (id: string) => `[data-task-row="${id}"]`;

/** Read the place of task *id* before the dialog opens. */
export function returnPlace(id: string, root: Pick<RowNode, "querySelector">): ReturnTo {
  const row = root.querySelector(rowOf(id));
  const list = row?.parentElement ?? null;
  const ids = list
    ? Array.from(list.querySelectorAll(ROW), (el) => el.getAttribute("data-task-row") ?? "")
    : [];
  const at = ids.indexOf(id);
  return { ids: [id, ids[at + 1], at > 0 ? ids[at - 1] : undefined].filter((x): x is string => Boolean(x)), list };
}

/** The element to focus. The list of the row comes before the whole page. */
export function returnTarget(place: ReturnTo, root: Pick<RowNode, "querySelector">): RowNode | null {
  if (place.selector) return root.querySelector(place.selector);
  const home = place.list?.isConnected ? place.list : null;
  for (const scope of home ? [home, root] : [root]) {
    for (const id of place.ids) {
      const row = scope.querySelector(rowOf(id));
      if (row) return row.matches(FOCUSABLE) ? row : (row.querySelector(FOCUSABLE) ?? row);
    }
  }
  return null;
}

/**
 * Give the focus back, and keep it while the screen reads again: a row that
 * moves away takes the focus with it. It stops at the member's first press of
 * a key or of the pointer, and it never scrolls the page.
 */
export function returnFocus(place: ReturnTo, doc: Document = document, forMs = 15000, everyMs = 100): void {
  if (!place.ids.length && !place.selector) return;
  let stopped = false;
  const signs = ["pointerdown", "keydown"] as const;
  const stop = () => {
    stopped = true;
    for (const sign of signs) doc.removeEventListener(sign, stop, true);
  };
  for (const sign of signs) doc.addEventListener(sign, stop, true);
  let given: Element | null = null;
  let left = forMs;
  const step = () => {
    if (stopped) return;
    const active = doc.activeElement;
    const lost = !active || !active.isConnected || active === doc.body || active.tagName === "MAIN";
    if (lost) {
      const target = returnTarget(place, doc as unknown as RowNode);
      if (target) {
        if (!target.matches(FOCUSABLE)) target.setAttribute("tabindex", "-1");
        target.focus({ preventScroll: true });
        given = doc.activeElement;
      }
    } else if (given && active !== given) {
      stop();
      return;
    }
    left -= everyMs;
    if (left > 0) setTimeout(step, everyMs);
    else stop();
  };
  setTimeout(step, everyMs);
}
