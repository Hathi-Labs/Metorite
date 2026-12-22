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
 * {@link PAGE_HOST_MOVE}, and `CustomScreen` mounts a fresh frame with a new nonce and does not count the events of the
 * moved one. The page sends the event, so a screen cannot fake it: the frame is another origin.
 *
 * **The order of a layout switch (PR 4764 review P0).** The desktop layout and the phone layout are two React trees.
 * React removes the old tree, with its `<main>`, in the mutation phase, and it gives the new `<main>` to its ref only
 * later, in the layout phase. By then the host is out of the page, and no move can keep a frame. So the ref of each
 * `<main>` is {@link pageHostRef}: its cleanup runs while the old `<main>` is still in the page, and it parks the host
 * in `<body>`. The new `<main>` then takes it from there. Both moves keep the frame.
 *
 * Fence: `pageHost.test.ts`, `e2e/studio-screen-frame.spec.ts` (the two React trees of the shell, with a custom
 * screen), and the iframe case of `e2e/shell-hosts-keep-state.spec.ts` (the real `AppShell`).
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

/**
 * The ref of each `<main>` of the shell: the main takes the host. React 19 runs the returned cleanup while the main is
 * still in the page, before it removes the main's tree. The cleanup parks the host in `<body>`, so a switch of layout
 * moves the host twice and never drops it out of the page. A host that another main holds already stays there.
 */
export function pageHostRef(host: Element | null): (main: HTMLElement | null) => (() => void) | undefined {
  return (main) => {
    if (!main || !host) return undefined;
    movePageHost(main, host);
    return () => {
      const body = main.ownerDocument?.body;
      if (body && host.parentNode === main && main.isConnected) movePageHost(body, host);
    };
  };
}
