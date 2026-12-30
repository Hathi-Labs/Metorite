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
  focus(): void;
  isConnected: boolean;
}

export interface ReturnTo {
  /** The row, then the next one, then the one before it. */
  ids: string[];
  /** The list that held the row. */
  list: RowNode | null;
}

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
 * moves away takes the focus with it. It stops as soon as the member puts the
 * focus somewhere else.
 */
export function returnFocus(place: ReturnTo, doc: Document = document, forMs = 15000, everyMs = 100): void {
  if (!place.ids.length) return;
  let given: Element | null = null;
  let left = forMs;
  const step = () => {
    const active = doc.activeElement;
    const lost = !active || !active.isConnected || active === doc.body || active.tagName === "MAIN";
    if (lost) {
      const target = returnTarget(place, doc as unknown as RowNode);
      if (target) {
        if (!target.matches(FOCUSABLE)) target.setAttribute("tabindex", "-1");
        target.focus();
        given = doc.activeElement;
      }
    } else if (given && active !== given) {
      return;
    }
    left -= everyMs;
    if (left > 0) setTimeout(step, everyMs);
  };
  setTimeout(step, everyMs);
}
