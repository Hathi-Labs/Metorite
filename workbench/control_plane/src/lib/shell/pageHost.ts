/**
 * The move of the page host between the `<main>` of the two layouts of the shell (task 4807), with no false
 * refusal of a custom screen (task 5566).
 *
 * The shell draws the page once, in a host node, and moves the host to the `<main>` of the layout that shows: the
 * desktop frame or the phone frame. A browser reloads each iframe of a subtree that `appendChild` moves. The frame
 * of a custom screen then fires `pagehide` and a second `load`, and the watch of the frame read that as an escape:
 * "The page stopped this screen, because it tried to leave its frame" (`lib/studio/frameWatch.ts`). A member who
 * turned a tablet saw a false security refusal.
 *
 * `moveBefore` moves a node and keeps the state of its iframes, so the screen keeps running and keeps what the member
 * typed. A browser with no `moveBefore` reloads the frame on the move. There the shell first sends
 * {@link PAGE_HOST_MOVE}, and `CustomScreen` mounts a fresh frame and does not count the events of the moved one.
 * The page sends the event, so a screen cannot fake it: the frame is another origin.
 *
 * Fence: `pageHost.test.ts`, and the move cases of `e2e/studio-custom-screen.spec.ts`.
 */

/** The event of a move that reloads the frames of the host. Its `detail.host` is the node that moves. */
export const PAGE_HOST_MOVE = "cc:page-host-move";

export interface PageHostMoveDetail {
  host: Node;
}

type MoveBefore = (node: Node, child: Node | null) => void;

/** Put `host` at the end of `main`. A host in `main` already stays where it is. */
export function movePageHost(main: Element, host: Element): void {
  if (host.parentNode === main) return;
  const moveBefore = (main as Element & { moveBefore?: MoveBefore }).moveBefore;
  if (host.isConnected && main.isConnected && typeof moveBefore === "function") {
    try {
      moveBefore.call(main, host, null);
      return;
    } catch {
      // The browser refused the move, such as across documents. The plain move below runs.
    }
  }
  // A host that is in no document yet holds no running frame, so its first placement says nothing.
  if (host.isConnected && typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent<PageHostMoveDetail>(PAGE_HOST_MOVE, { detail: { host } }));
  }
  main.appendChild(host);
}
