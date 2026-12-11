/** An idle page reads its list again (TC-4): each minute while it shows, and when its tab comes back. */
import { describe, expect, it } from "vitest";

import { LIST_POLL_MS, startListPoll } from "./listPoll";

function world() {
  let tick: (() => void) | null = null;
  let onChange: (() => void) | null = null;
  const seen = { reads: 0, ms: 0 };
  const doc = {
    visibilityState: "visible" as DocumentVisibilityState,
    addEventListener: (name: string, fn: () => void) => {
      if (name === "visibilitychange") onChange = fn;
    },
    removeEventListener: (_name: string, fn: () => void) => {
      if (onChange === fn) onChange = null;
    },
  };
  const stop = startListPoll({
    doc: doc as unknown as Document,
    read: () => {
      seen.reads += 1;
    },
    setIntervalFn: (fn, ms) => {
      tick = fn;
      seen.ms = ms;
      return 7;
    },
    clearIntervalFn: (handle) => {
      if (handle === 7) tick = null;
    },
  });
  return { doc, seen, stop, tick: () => tick?.(), change: () => onChange?.() };
}

describe("the list poll", () => {
  it("reads each minute, and not before", () => {
    const w = world();
    expect([w.seen.reads, w.seen.ms, LIST_POLL_MS]).toEqual([0, 60_000, 60_000]);
    w.tick();
    w.tick();
    expect(w.seen.reads).toBe(2);
  });

  it("reads when the tab comes back, and never while it is hidden", () => {
    const w = world();
    w.doc.visibilityState = "hidden";
    w.change();
    w.tick();
    expect(w.seen.reads).toBe(0);
    w.doc.visibilityState = "visible";
    w.change();
    expect(w.seen.reads).toBe(1);
  });

  it("stops with the page", () => {
    const w = world();
    w.stop();
    w.tick();
    w.change();
    expect(w.seen.reads).toBe(0);
  });
});
