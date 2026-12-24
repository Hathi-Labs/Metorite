/**
 * SHARE-1f-2 round 4 (task 6600): a code screen whose member gets a larger role while the frame stays. The test drives
 * the real `CustomScreen`, with the real bridge dispatcher, over a small list of hook slots, because there is no DOM here.
 *
 * Mutation A: a new memory for each dispatcher. "a new door" turns red.
 * Mutation B: no new memory for a new job. "a new load" turns red.
 * Mutation C: note the closed keys only. "a role that only reads" turns red.
 */
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({
  slots: [] as { v?: unknown; deps?: unknown[]; off?: () => void }[], at: 0,
  layout: [] as (() => void)[], late: [] as (() => void)[],
  bridge: null as null | { dispatcher: (call: { method: string; args: unknown[] }) => Promise<unknown> },
}));
vi.mock("react", async (real) => {
  const React = await real<typeof import("react")>();
  const slot = () => (h.slots[h.at] ??= {}, h.slots[h.at++]);
  const same = (a: unknown[] | undefined, b: unknown[] | undefined) => !!a && !!b && a.length === b.length && a.every((x, i) => Object.is(x, b[i]));
  const memo = (make: () => unknown, deps: unknown[]) => {
    const s = slot();
    if (!same(s.deps, deps)) { s.v = make(); s.deps = deps; }
    return s.v;
  };
  const effect = (queue: "layout" | "late") => (run: () => void | (() => void), deps?: unknown[]) => {
    const s = slot();
    if (same(s.deps, deps)) return;
    s.deps = deps;
    h[queue].push(() => { s.off?.(); s.off = run() ?? undefined; });
  };
  return {
    ...React,
    useState: (init: unknown) => {
      const s = slot();
      if (!("v" in s)) s.v = typeof init === "function" ? init() : init;
      return [s.v, (v: unknown) => { s.v = typeof v === "function" ? v(s.v) : v; }];
    },
    useRef: (init: unknown) => { const s = slot(); if (!("v" in s)) s.v = { current: init }; return s.v; },
    useMemo: memo, useCallback: (fn: unknown, deps: unknown[]) => memo(() => fn, deps),
    useEffect: effect("late"), useLayoutEffect: effect("layout"), useContext: () => null,
  };
});
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { email: "a@example.com" } }) }));
vi.mock("@/lib/shell/shellPrefs", async (real) => ({
  ...await real<object>(), useStudioCodeFirstOn: () => true, useStudioFileUploadOn: () => false, useStudioArtOn: () => false,
  useStudioScreenClickWritesOn: () => true, useStudioMapsOn: () => false, useStudioMapsRouteOn: () => false, useStudioMapsPlaceOn: () => false,
}));
vi.mock("@/lib/studio/screenCompile", () => ({
  COMPILER_VERSION: "1", codeError: () => ({}), loadScreenRuntime: async () => ({ version: "1", js: "", css: "" }), loadScreenVendors: async () => [],
  screenCompiler: () => ({ compile: async () => ({ ok: true, js: "", css: "", vendors: [] }) }),
}));
vi.mock("@/app/build/apps/lib/ccBridge", async (real) => {
  const mod = await real<typeof import("@/app/build/apps/lib/ccBridge")>();
  return {
    ...mod,
    useCcBridge: (_slug: string, opts: never) => { h.bridge = opts; },
    screenDispatcher: (opts: Parameters<typeof mod.screenDispatcher>[0]) => mod.screenDispatcher({ ...opts, clickGate: { take: () => true, stamp: () => undefined } }),
  };
});

import { oldScreenReason } from "@/app/build/apps/lib/ccBridge";
import CustomScreen from "@/components/studio/CustomScreen";
import { type Rights, parseCan } from "@/lib/studio/memberCan";

const VERBS = ["list", "get", "create", "update"];
const HID = ["done", "memo", "num"];
const rights = (can: unknown): Rights => ({ owner: false, can: parseCan(can), childOf: { "job.lines": "part" } });
/** A role that only reads: the gateway gives no closed key, because the role writes nothing. */
const READS = rights({ job: { verbs: ["list", "get"], closed: [], unread: HID }, part: { verbs: ["list"], closed: [], unread: ["price"] } });
const GROWN = rights({ job: { verbs: VERBS, closed: [], unread: [] }, part: { verbs: VERBS, closed: [], unread: [] } });

/** The block of one screen. `show` renders it with new props until nothing waits. */
function block(first: Rights) {
  const ask = vi.fn(async (..._a: unknown[]) => ({ ok: true }));
  let props = { screenId: "s", files: { "index.tsx": "a" }, door: { scope: "t" }, onNavigate: () => undefined, onAsk: ask, rights: first } as unknown as Parameters<typeof CustomScreen>[0];
  const show = async (more: object = {}) => {
    props = { ...props, ...more } as typeof props;
    for (let i = 0; i < 6; i += 1) {
      h.at = 0;
      CustomScreen(props);
      for (const queue of [h.layout, h.late]) for (const run of queue.splice(0)) run();
      await new Promise((r) => setTimeout(r, 0));
    }
  };
  const save = (data: object, action = "object:job.update") => h.bridge!.dispatcher({ method: "door.run", args: [action, action.endsWith("update") ? { id: "r1", data } : { data }] })
    .then(() => "ran", (e: { reason?: string; message: string }) => e.reason ?? e.message);
  return { ask, show, save };
}

beforeEach(() => {
  h.slots.forEach((s) => s.off?.());
  Object.assign(h, { slots: [], at: 0, layout: [], late: [], bridge: null });
  vi.stubGlobal("document", { hidden: false, addEventListener: () => undefined, removeEventListener: () => undefined });
  vi.stubGlobal("window", { addEventListener: () => undefined, removeEventListener: () => undefined });
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
});

afterAll(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("a role that grows while the frame of a code screen stays", () => {
  it("a role that only reads, which then writes: the save of the old blanks stops, on the record and on a line", async () => {
    const b = block(READS);
    await b.show();
    await b.show({ rights: GROWN });
    expect(await b.save({ title: "a", memo: "", num: null, done: false })).toBe(oldScreenReason("memo"));
    expect(await b.save({ title: "a", done: false })).toBe(oldScreenReason("done"));
    expect(await b.save({ lines: [{ id: "l1", data: { text: "x", price: null } }] })).toBe(oldScreenReason("price"));
    expect(b.ask).not.toHaveBeenCalled();
    // The rest goes out: a key that the member read, an undefined one, a new line and a new record.
    expect(await b.save({ title: "a", memo: undefined, lines: [{ data: { price: 1 } }] })).toBe("ran");
    expect(await b.save({ title: "a", memo: "x" }, "object:job.create")).toBe("ran");
  });
  it("a new door makes a new dispatcher, and the memory of the document stays", async () => {
    const b = block(READS);
    await b.show();
    // The door and the role change in one render, as `createDoorKeeper` does it.
    await b.show({ rights: GROWN, door: { scope: "t2" } });
    expect(await b.save({ memo: "" })).toBe(oldScreenReason("memo"));
    await b.show({ door: { scope: "t3" } });
    expect(await b.save({ memo: "" })).toBe(oldScreenReason("memo"));
  });
  it("a role that shrinks and grows with no call of the screen in between counts", async () => {
    const b = block(GROWN);
    await b.show();
    expect(await b.save({ memo: "x" })).toBe("ran");
    await b.show({ rights: READS });
    await b.show({ rights: GROWN });
    expect(await b.save({ memo: "" })).toBe(oldScreenReason("memo"));
  });
  it("a new load of the frame clears the memory", async () => {
    const b = block(READS);
    await b.show();
    await b.show({ rights: GROWN });
    await b.show({ files: { "index.tsx": "b" } });
    expect(await b.save({ memo: "", num: 1 })).toBe("ran");
  });
  it("an object that was not there, or that had no read, stops too. One that never had a read does not", async () => {
    const no = (more: object) => rights({ job: { verbs: VERBS, closed: [], unread: [] }, ...more });
    for (const first of [no({}), no({ part: { verbs: ["update"], closed: [], unread: [] } })]) {
      h.slots = [];
      const b = block(first);
      await b.show();
      await b.show({ rights: GROWN });
      expect(await b.save({ text: "" }, "object:part.update")).toBe(oldScreenReason("text"));
    }
    h.slots = [];
    const only = block(no({ part: { verbs: ["update"], closed: [], unread: [] } }));
    await only.show();
    expect(await only.save({ text: "x" }, "object:part.update")).toBe("ran");
  });
  it("a noted key that is now closed and readable goes to the door. An older gateway has no `unread`, so its closed keys count", async () => {
    const b = block(READS);
    await b.show();
    await b.show({ rights: rights({ job: { verbs: VERBS, closed: ["memo"], unread: [] } }) });
    expect(await b.save({ memo: "x" })).toBe("ran");
    h.slots = [];
    const old = block(rights({ job: { verbs: VERBS, closed: ["memo"] } }));
    await old.show();
    await old.show({ rights: rights({ job: { verbs: VERBS, closed: [] } }) });
    expect(await old.save({ title: "a" })).toBe("ran");
    expect(await old.save({ memo: "" })).toBe(oldScreenReason("memo"));
  });
  it("the owner and the flag off note nothing and stop nothing", async () => {
    for (const who of [{ owner: true }, { owner: false }] as Rights[]) {
      h.slots = [];
      const b = block(who);
      await b.show();
      expect(await b.save({ memo: "", num: null })).toBe("ran");
    }
  });
});
