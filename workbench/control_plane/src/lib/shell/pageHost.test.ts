/**
 * Task 5566 fence: the shell moves the page host with `moveBefore` where the browser has it, so a custom screen keeps
 * running. With no `moveBefore`, it sends PAGE_HOST_MOVE BEFORE the plain move, so `CustomScreen` can remount its
 * frame and not read the reload as an escape. The real browser case is in `e2e/studio-custom-screen.spec.ts`.
 *
 * The tests run in Node with no DOM, so the nodes are small fakes, and `window` is an EventTarget.
 *
 * Mutations, each red: call `appendChild` first; send the event after the move; send it for a host in no document.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PAGE_HOST_MOVE, type PageHostMoveDetail, movePageHost } from "./pageHost";

class FakeNode {
  parentNode: FakeNode | null = null;
  isConnected = false;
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
