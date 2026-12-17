/**
 * When the list of the groups reads again (TC-4).
 *
 * A person can leave the list of a group while the page is open and idle. The
 * server closes the group at once, and no click of the page would ask it. So
 * the page reads the list again every {@link LIST_POLL_MS} while it shows, and
 * when its tab comes back. The answer takes the messages off the screen.
 *
 * Pure, so `listPoll.test.ts` drives it with no DOM.
 */

/** How long an idle page can keep messages that the person may not read. */
export const LIST_POLL_MS = 60_000;

export interface ListPollParts {
  doc: Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;
  /** Read the list from the server. */
  read: () => void;
  setIntervalFn: (fn: () => void, ms: number) => unknown;
  clearIntervalFn: (handle: unknown) => void;
}

/** Start the reads. The returned function ends them. */
export function startListPoll({ doc, read, setIntervalFn, clearIntervalFn }: ListPollParts): () => void {
  const readWhenShown = () => {
    if (doc.visibilityState === "visible") read();
  };
  const timer = setIntervalFn(readWhenShown, LIST_POLL_MS);
  doc.addEventListener("visibilitychange", readWhenShown);
  return () => {
    clearIntervalFn(timer);
    doc.removeEventListener("visibilitychange", readWhenShown);
  };
}
