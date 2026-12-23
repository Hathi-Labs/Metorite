/**
 * What a page of a live app can still send (task 6459).
 *
 * The parent of a screen frame limits the changes of one page: 5 approval cards (L1c D5), and 30 clicked saves
 * where a click stores at once (L1e D6). Only the parent knows both counts, so a screen asks it and never counts
 * for itself. A screen that counts is wrong when a click stores at once, and when a card never opened.
 */
import { useEffect, useState } from "react";

import type { PageChanges, StudioDataDoor } from "@/lib/studio/dataDoor";

/** A door with no limit: a preview, a test door and an old page. */
const NO_LIMIT: PageChanges = Object.freeze({ left: Number.POSITIVE_INFINITY, card: false });

/** How often a page that waits for a write looks for an open card. */
const LOOK_MS = 1000;

/**
 * Ask the page for its changes: at once when no write waits, and each second while one waits. A fast write shows no
 * card words, so the first look of a write comes after a moment. Answers the function that stops it.
 */
export function watchChanges(door: StudioDataDoor, busy: boolean, tell: (now: PageChanges) => void): () => void {
  let live = true;
  const look = () => {
    door.changes?.().then((c) => { if (live) tell(c); }, () => undefined);
  };
  if (!busy) look();
  const timer = busy && door.changes ? setInterval(look, LOOK_MS) : undefined;
  return () => {
    live = false;
    clearInterval(timer);
  };
}

/**
 * How many changes the page can still send, and whether an approval card waits now. `busy` is true while the
 * screen waits for a write. The hook asks again after each write.
 *
 *     const { left, card } = useChangesLeft(door, saving);
 *     <Button disabled={left <= 0} onClick={save}>Save</Button>
 *     {card ? <p role="status">Approve the change in the card under the app.</p> : null}
 */
export function useChangesLeft(door: StudioDataDoor, busy: boolean): PageChanges {
  const [now, setNow] = useState<PageChanges>(NO_LIMIT);
  useEffect(() => {
    // A card of the write before is never the card of this one, also when the last look failed.
    if (busy) setNow((last) => (last.card ? { ...last, card: false } : last));
    return watchChanges(door, busy, setNow);
  }, [door, busy]);
  return door.changes ? { left: now.left, card: busy && now.card } : NO_LIMIT;
}
