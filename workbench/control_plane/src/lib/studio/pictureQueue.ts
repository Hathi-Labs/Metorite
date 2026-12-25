/**
 * The turns of the small pictures of a record (task 6781). Pure of React, so a node test drives them.
 *
 * The serve route streams three files of an organization at one time (`files.py` `STREAMS_PER_ORG`), and a picture
 * takes a slot. So the page loads ONE picture at a time. The other slots stay free for a download of a colleague.
 *
 * Fence: `pictureQueue.test.ts`.
 */

/** The waits before a new try of a picture that did not come. The route says "busy" for a short time only. */
export const PICTURE_RETRY_MS: readonly number[] = [1500, 4000];

export interface Turns {
  /** Wait for a turn. `go` runs at the turn, now or later. The answer gives the turn back, and it works once. */
  take(go: () => void): () => void;
}

export function makeTurns(most: number): Turns {
  let running = 0;
  const waiting: { go: () => void; on: boolean }[] = [];
  const next = () => {
    while (running < most && waiting.length > 0) {
      const one = waiting.shift()!;
      one.on = true;
      running += 1;
      one.go();
    }
  };
  return {
    take(go) {
      const one = { go, on: false };
      let given = false;
      waiting.push(one);
      next();
      return () => {
        if (given) return;
        given = true;
        if (one.on) running -= 1;
        else waiting.splice(waiting.indexOf(one), 1);
        next();
      };
    },
  };
}

/** The one queue of the page. */
export const pictureTurns: Turns = makeTurns(1);
