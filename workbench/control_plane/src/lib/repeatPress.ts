/**
 * THE guard against the second press of a double click or a double tap.
 *
 * A Done takes its row off the list at the first press. The next row then
 * moves up under the pointer or the finger, and the second press would act on
 * that row unseen. So a press on the SAME spot, at once, is ignored.
 *
 * Each control that removes its own row from a list asks `isSecondPress`
 * first: the inbox (MW-1, task 3753) and My Day (task 6714). The dialog gate
 * in `SubtaskPromptHost` uses `isRepeatPress`, and a pick in `ContextMenu` notes
 * its press here. Fences: `inboxDone.test.ts` and
 * `shell/doublePress.test.ts`.
 */

export interface Press {
  x: number;
  y: number;
  at: number;
}

/** The same spot again, at once. The first press removed its row, so the next
 *  row's control is now under the pointer or the finger. */
export function isRepeatPress(last: Press | null, next: Press): boolean {
  return (
    !!last &&
    next.at - last.at < 500 &&
    Math.abs(next.x - last.x) < 80 &&
    Math.abs(next.y - last.y) < 30
  );
}

/** One for all the rows: the second press lands on another row's control. */
let lastPress: Press | null = null;

/** What the guard reads of a click. */
export type PressEvent = { detail: number; clientX: number; clientY: number; timeStamp: number };

/** Whether this click is the second one of a double press. It also remembers
 *  the click, so call it once for each click. */
export function isSecondPress(e: PressEvent): boolean {
  // A keyboard press reports a `detail` of 0, and passes.
  if (e.detail === 0) return false;
  const press = { x: e.clientX, y: e.clientY, at: e.timeStamp };
  const repeat = e.detail > 1 || isRepeatPress(lastPress, press);
  lastPress = press;
  return repeat;
}
