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

import { OLD_SCREEN_REASON, closedKeyReason } from "@/app/build/apps/lib/ccBridge";
import CustomScreen from "@/components/studio/CustomScreen";
import { ROLE_SENTENCE, type Rights, parseCan } from "@/lib/studio/memberCan";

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
    expect(await b.save({ title: "a", memo: "", num: null, done: false })).toBe(OLD_SCREEN_REASON);
    expect(await b.save({ title: "a", done: false })).toBe(OLD_SCREEN_REASON);
    expect(await b.save({ lines: [{ id: "l1", data: { text: "x", price: null } }] })).toBe(OLD_SCREEN_REASON);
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
    expect(await b.save({ memo: "" })).toBe(OLD_SCREEN_REASON);
    await b.show({ door: { scope: "t3" } });
    expect(await b.save({ memo: "" })).toBe(OLD_SCREEN_REASON);
  });
  it("a role that shrinks and grows with no call of the screen in between counts", async () => {
    const b = block(GROWN);
    await b.show();
    expect(await b.save({ memo: "x" })).toBe("ran");
    await b.show({ rights: READS });
    await b.show({ rights: GROWN });
    expect(await b.save({ memo: "" })).toBe(OLD_SCREEN_REASON);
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
      expect(await b.save({ text: "" }, "object:part.update")).toBe(OLD_SCREEN_REASON);
    }
    h.slots = [];
    const only = block(no({ part: { verbs: ["update"], closed: [], unread: [] } }));
    await only.show();
    expect(await only.save({ text: "x" }, "object:part.update")).toBe("ran");
  });
  it("a noted key that is now closed and readable stops, also with a typed value. An older gateway has no `unread`, so its closed keys count", async () => {
    const b = block(READS);
    await b.show();
    await b.show({ rights: rights({ job: { verbs: VERBS, closed: ["memo"], unread: [] } }) });
    for (const memo of ["x", "", null]) expect(await b.save({ memo })).toBe(OLD_SCREEN_REASON);
    expect(await b.save({ title: "a", memo: undefined })).toBe("ran");
    // A closed key that this frame never noted goes to the door, which takes an unchanged value.
    h.slots = [];
    const never = block(rights({ job: { verbs: VERBS, closed: ["memo"], unread: [] } }));
    await never.show();
    expect(await never.save({ memo: "x" })).toBe("ran");
    h.slots = [];
    const old = block(rights({ job: { verbs: VERBS, closed: ["memo"] } }));
    await old.show();
    await old.show({ rights: rights({ job: { verbs: VERBS, closed: [] } }) });
    expect(await old.save({ title: "a" })).toBe("ran");
    expect(await old.save({ memo: "" })).toBe(OLD_SCREEN_REASON);
  });
  it("the rights of the page are old, and the door has a larger role: a key that is hidden now stops, closed or not", async () => {
    // The member writes `job` and only reads `part`. An admin gives the role that writes `part`, and the page reads nothing again.
    const old = (shut: string[]) => rights({ job: { verbs: VERBS, closed: shut, unread: ["total"] }, part: { verbs: ["list", "get"], closed: [], unread: ["price"] } });
    const line = { lines: [{ id: "l1", data: { text: "a", price: null } }] };
    const b = block(old(["lines"]));
    await b.show();
    expect(await b.save(line)).toBe(closedKeyReason("lines"));
    // Also a line that names no hidden key: the page knows that the member writes no line.
    expect(await b.save({ lines: [{ id: "l1", data: { text: "a" } }] })).toBe(closedKeyReason("lines"));
    // `total` is a computed key: hidden, and not closed.
    expect(await b.save({ title: "a", total: null })).toBe(closedKeyReason("total"));
    expect(b.ask).not.toHaveBeenCalled();
    // No line holds no value, and an undefined key never leaves the page.
    expect(await b.save({ title: "a", lines: [], total: undefined })).toBe("ran");
    h.slots = [];
    const open = block(old([]));
    await open.show();
    expect(await open.save(line)).toBe(closedKeyReason("price"));
    expect(await open.save({ text: "a", price: null }, "object:part.update")).toBe(ROLE_SENTENCE);
    expect(open.ask).not.toHaveBeenCalled();
    expect(await open.save({ lines: [{ id: "l1", data: { text: "a" } }] })).toBe("ran");
  });
  it("three roles: one hides the key, one shows it, and one writes it that the page does not know. The old blank stops", async () => {
    const can = (unread: string[]) => rights({ job: { verbs: VERBS, closed: ["num"], unread: unread.filter((k) => k === "num") },
      part: { verbs: VERBS, closed: ["price"], unread: unread.filter((k) => k === "price") } });
    const b = block(can(["num", "price"]));
    await b.show();
    await b.show({ rights: can([]) });
    expect(await b.save({ title: "a", num: null })).toBe(OLD_SCREEN_REASON);
    expect(await b.save({ lines: [{ id: "l1", data: { text: "a", price: null } }] })).toBe(OLD_SCREEN_REASON);
    expect(b.ask).not.toHaveBeenCalled();
    expect(await b.save({ title: "a", lines: [{ id: "l1", data: { text: "a" } }] })).toBe("ran");
    // An object that had no read at the start: a closed key of it stops too.
    h.slots = [];
    const late = block(rights({ job: { verbs: VERBS, closed: [], unread: [] }, part: { verbs: ["update"], closed: ["price"], unread: [] } }));
    await late.show();
    await late.show({ rights: can([]) });
    expect(await late.save({ price: 5 }, "object:part.update")).toBe(OLD_SCREEN_REASON);
  });
  it("an object with no list and no get stops a key that was noted, and no other key", async () => {
    const part = (unread: string[]) => rights({ part: { verbs: ["update"], closed: [], unread } });
    const b = block(part(["price"]));
    await b.show();
    await b.show({ rights: part([]) });
    expect(await b.save({ price: 5 }, "object:part.update")).toBe(OLD_SCREEN_REASON);
    expect(await b.save({ text: "a" }, "object:part.update")).toBe("ran");
  });
  it("an object with no list and no get in the same window: a hidden key stops, and one with no hidden key goes out", async () => {
    const part = (unread: string[]) => rights({ job: { verbs: VERBS, closed: [], unread: [] }, part: { verbs: ["update"], closed: [], unread } });
    for (const [unread, words] of [[["text", "price"], closedKeyReason("price")], [[], "ran"]] as const) {
      h.slots = [];
      const b = block(part([...unread]));
      await b.show();
      expect(await b.save({ price: 5 }, "object:part.update")).toBe(words);
      expect(await b.save({ lines: [{ id: "l1", data: { price: 5 } }] })).toBe(words);
    }
    // An object that the rights do not name was never read.
    h.slots = [];
    const none = block(rights({ job: { verbs: VERBS, closed: [], unread: [] } }));
    await none.show();
    expect(await none.save({ lines: [{ id: "l1", data: { price: null } }] })).toBe(OLD_SCREEN_REASON);
    expect(await none.save({ lines: [{ data: { price: 5 } }] })).toBe("ran");
  });
  it("an empty list of a closed key leaves each new line, on a create and on an update", async () => {
    const b = block(rights({ job: { verbs: VERBS, closed: ["tags"], unread: [] }, part: { verbs: VERBS, closed: ["tags"], unread: [] } }));
    await b.show();
    const lines = [{ data: { text: "a", tags: [] } }, { id: undefined, data: { tags: [], done: [] } }, { id: "l1", data: { tags: [] } }];
    const sent = [{ data: { text: "a" } }, { id: undefined, data: { done: [] } }, { id: "l1", data: { tags: [] } }];
    expect(await b.save({ title: "a", tags: [], lines })).toBe("ran");
    expect(b.ask.mock.calls[0][1]).toEqual({ id: "r1", data: { title: "a", tags: [], lines: sent } });
    expect(await b.save({ title: "a", tags: [], lines }, "object:job.create")).toBe("ran");
    expect(b.ask.mock.calls[1][1]).toEqual({ data: { title: "a", lines: sent } });
    // The body stays the one that the screen gave when nothing leaves it.
    const same = { id: "r1", data: { lines: [{ data: { text: "a" } }] } };
    await h.bridge!.dispatcher({ method: "door.run", args: ["object:job.update", same] });
    expect(b.ask.mock.calls[2][1]).toBe(same);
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
