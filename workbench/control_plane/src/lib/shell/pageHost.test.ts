/**
 * Task 5566 fence: the shell moves the page host with `moveBefore` where the browser has it, so a custom screen keeps
 * running. With no `moveBefore`, it sends PAGE_HOST_MOVE BEFORE the plain move, so `CustomScreen` can remount its
 * frame and not read the reload as an escape. `pageHostRef` parks the host in `<body>` before React removes the old
 * `<main>` (PR 4764 review P0). The real browser cases are in `e2e/studio-screen-frame.spec.ts` and
 * `e2e/shell-hosts-keep-state.spec.ts`.
 *
 * The tests run in Node with no DOM, so the nodes are small fakes, and `window` is an EventTarget.
 *
 * Mutations, each red: call `appendChild` first; send the event after the move; send it for a host in no document.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PAGE_HOST_MOVE, type PageHostMoveDetail, movePageHost, pageHostRef } from "./pageHost";

class FakeNode {
  parentNode: FakeNode | null = null;
  isConnected = false;
  ownerDocument: { body: FakeNode } | null = null;
  appendChild = vi.fn((node: FakeNode) => {
    node.parentNode = this;
    node.isConnected = this.isConnected;
    return node;
  });
}

const asEl = (n: FakeNode) => n as unknown as Element;

function setup() {
  const a = new FakeNode();
  const b = new FakeNode();
  a.isConnected = true;
  b.isConnected = true;
  return { a, b, host: new FakeNode() };
}

beforeEach(() => {
  vi.stubGlobal("window", new EventTarget());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function listen(): { seen: { host: Node; parent: unknown }[]; stop: () => void } {
  const seen: { host: Node; parent: unknown }[] = [];
  const onMove = (e: Event) => {
    const d = (e as CustomEvent<PageHostMoveDetail>).detail;
    seen.push({ host: d.host, parent: (d.host as unknown as FakeNode).parentNode });
  };
  window.addEventListener(PAGE_HOST_MOVE, onMove);
  return { seen, stop: () => window.removeEventListener(PAGE_HOST_MOVE, onMove) };
}

describe("movePageHost (task 5566)", () => {
  it("uses moveBefore for a host that is in the page, and sends no event", () => {
    const { a, b, host } = setup();
    a.appendChild(host);
    const moveBefore = vi.fn(function (this: FakeNode, node: FakeNode) { node.parentNode = this; });
    (b as unknown as { moveBefore: typeof moveBefore }).moveBefore = moveBefore;
    const ear = listen();
    movePageHost(asEl(b), asEl(host));
    ear.stop();
    expect(moveBefore).toHaveBeenCalledWith(host, null);
    expect(b.appendChild).not.toHaveBeenCalled();
    expect(host.parentNode).toBe(b);
    expect(ear.seen).toEqual([]);
  });

  it("with no moveBefore, sends the event while the host is still in its old place, then moves it", () => {
    const { a, b, host } = setup();
    a.appendChild(host);
    const ear = listen();
    movePageHost(asEl(b), asEl(host));
    ear.stop();
    expect(ear.seen).toEqual([{ host, parent: a }]);
    expect(b.appendChild).toHaveBeenCalledWith(host);
    expect(host.parentNode).toBe(b);
  });

  it("falls back to the plain move, with the event, when moveBefore throws", () => {
    const { a, b, host } = setup();
    a.appendChild(host);
    (b as unknown as { moveBefore: () => void }).moveBefore = () => { throw new Error("refused"); };
    const ear = listen();
    movePageHost(asEl(b), asEl(host));
    ear.stop();
    expect(ear.seen).toHaveLength(1);
    expect(host.parentNode).toBe(b);
  });

  it("places a host that is in no document with no event, and leaves a host that is in place alone", () => {
    const { a, host } = setup();
    const ear = listen();
    movePageHost(asEl(a), asEl(host));
    expect(host.parentNode).toBe(a);
    expect(a.appendChild).toHaveBeenCalledTimes(1);
    movePageHost(asEl(a), asEl(host));
    ear.stop();
    expect(a.appendChild).toHaveBeenCalledTimes(1);
    expect(ear.seen).toEqual([]);
  });
});

describe("pageHostRef (PR 4764 review P0)", () => {
  function shell() {
    const body = new FakeNode();
    body.isConnected = true;
    const doc = { body };
    const main = new FakeNode();
    main.isConnected = true;
    main.ownerDocument = doc;
    const next = new FakeNode();
    next.isConnected = true;
    next.ownerDocument = doc;
    const host = new FakeNode();
    return { body, main, next, host };
  }

  it("puts the host in the main, and its cleanup parks the host in <body> while the main is still in the page", () => {
    const { body, main, next, host } = shell();
    const ref = pageHostRef(asEl(host));
    const cleanup = ref(main as unknown as HTMLElement);
    expect(host.parentNode).toBe(main);
    // React removes the old main's tree after this cleanup, and gives the new main to the ref after that.
    cleanup?.();
    expect(host.parentNode).toBe(body);
    ref(next as unknown as HTMLElement);
    expect(host.parentNode).toBe(next);
  });

  it("parks nothing when another main holds the host already, or when the main left the page", () => {
    const { main, next, host } = shell();
    const ref = pageHostRef(asEl(host));
    const cleanupMain = ref(main as unknown as HTMLElement);
    ref(next as unknown as HTMLElement);
    expect(host.parentNode).toBe(next);
    cleanupMain?.();
    expect(host.parentNode).toBe(next);
    const cleanupNext = ref(next as unknown as HTMLElement);
    next.isConnected = false;
    cleanupNext?.();
    expect(host.parentNode).toBe(next);
  });

  it("does nothing for a null main or no host", () => {
    expect(pageHostRef(null)(new FakeNode() as unknown as HTMLElement)).toBeUndefined();
    expect(pageHostRef(asEl(new FakeNode()))(null)).toBeUndefined();
  });
});
