// CRM-U17b-2b: the controls of PipelineSettings that save on change use
// `useAction` and `SaveMark` (spec crm_platform.md section 20.21).
//
// The runner has no DOM. The rules run through the real runner of `useAction`
// and the real undo stack over a fake API. `crmU17b2bScreen.test.ts` drives
// the screen itself.
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { EMPTY_UNDO, createUndoRunner, record, type UndoEntry } from "@/lib/undo";
import { createActionRunner } from "@/lib/useAction";

import {
  HIDE_FAILED,
  ORDER_FAILED,
  reasonHideSpec,
  reasonOrderSpec,
  reasonRenameSpec,
  restoreOrder,
  stageOrderSpec,
  type SettingsWrite,
} from "../lib/saveUndo";
import { useCrmStore } from "../lib/store";
import type { LostReason, Status, StatusKind } from "../lib/types";
import { claimCrmScope, crmUndoScope, leaveCrm } from "../lib/undoScope";

function stack() {
  let s = EMPTY_UNDO;
  const undo = createUndoRunner({ read: () => s, write: (next) => void (s = next), busy: () => {} });
  const host = { record: (e: UndoEntry) => void (s = record(s, e)), undoEntry: undo.undoEntry };
  return { undo, host, size: () => s.past.length };
}

const stage = (id: string, position: number, extra: Partial<Status> = {}): Status => ({
  id,
  name: id.toUpperCase(),
  color: "gray",
  position,
  type: "open",
  is_default: false,
  ...extra,
});

/** The stage store: an order must name every id once, as the route says. */
function fakeStages(...ids: string[]) {
  let order = [...ids];
  let zoho = true;
  const calls: string[] = [];
  const fail: { order?: Error } = {};
  return {
    calls,
    fail,
    order: () => (zoho ? "zoho" : order.join()),
    add: (id: string) => void order.push(id),
    remove: (id: string) => void (order = order.filter((x) => x !== id)),
    listStatuses: async (_kind: StatusKind) => order.map((id, i) => stage(id, i * 10)),
    orderStatuses: async (_kind: StatusKind, next: string[]) => {
      calls.push(`order ${next.join()}`);
      if (fail.order) throw fail.order;
      if (next.length !== order.length || next.some((id) => !order.includes(id))) {
        throw new Error("Send every deal status once.");
      }
      order = [...next];
      zoho = false;
    },
    resetStatusOrder: async (_kind: StatusKind) => {
      calls.push("reset");
      zoho = true;
    },
  };
}

function fakeReasons(...seed: LostReason[]) {
  const rows = new Map(seed.map((r) => [r.id, { ...r }]));
  const calls: string[] = [];
  const fail: { patch?: Error } = {};
  return {
    calls,
    fail,
    get: (id: string) => rows.get(id)!,
    add: (r: LostReason) => void rows.set(r.id, r),
    remove: (id: string) => void rows.delete(id),
    order: () => [...rows.values()].sort((a, b) => a.position - b.position).map((r) => r.id).join(),
    listLostReasons: async () => [...rows.values()].map((r) => ({ ...r })),
    patchLostReason: async (id: string, body: Partial<LostReason>) => {
      calls.push(`${id} ${JSON.stringify(body)}`);
      if (fail.patch) throw fail.patch;
      rows.set(id, { ...rows.get(id)!, ...body });
    },
  };
}

const write: SettingsWrite = async (work) => void (await work());
const A: LostReason = { id: "a", label: "Price", position: 0, hidden: false };
const B: LostReason = { id: "b", label: "Timing", position: 10 };
const C: LostReason = { id: "c", label: "Scope", position: 20 };

beforeEach(() => claimCrmScope(crmUndoScope("settings", "stages")));

describe("restoreOrder", () => {
  it("puts the old order back, drops a removed id and keeps a new one in place", () => {
    expect(restoreOrder(["a", "b", "c"], ["c", "a", "b"])).toEqual(["a", "b", "c"]);
    expect(restoreOrder(["a", "b", "c"], ["c", "a"])).toEqual(["a", "c"]);
    // "n" follows "c" now, so it follows "c" after the Undo.
    expect(restoreOrder(["a", "b", "c"], ["c", "n", "a", "b"])).toEqual(["a", "b", "c", "n"]);
    expect(restoreOrder(["a", "b"], ["n", "b", "a"])).toEqual(["n", "a", "b"]);
  });
});

describe("the stage order", () => {
  const move = (s: ReturnType<typeof fakeStages>, mode: "mirror" | "native", before: string[] | null) =>
    stageOrderSpec({ api: s, write, kind: "deal", mode, before, after: ["b", "a", "c"] });

  it("saves once, and Undo and redo put each order back, more than one time", async () => {
    const s = fakeStages("a", "b", "c");
    const u = stack();
    const mark = createActionRunner(u.host);
    await mark.run(move(s, "native", ["a", "b", "c"]));
    expect(s.calls).toEqual(["order b,a,c"]);
    expect(mark.get()).toMatchObject({ phase: "done", canUndo: true });
    await mark.undo();
    expect(s.order()).toBe("a,b,c");
    await u.undo.redo();
    expect(s.order()).toBe("b,a,c");
    await u.undo.undo();
    await u.undo.undo();
    expect(s.order()).toBe("a,b,c");
    mark.dispose();
  });

  it("gives the Zoho order back when no order was saved before", async () => {
    const s = fakeStages("a", "b", "c");
    const u = stack();
    const mark = createActionRunner(u.host);
    await mark.run(move(s, "mirror", null));
    await u.undo.undo();
    expect(s.order()).toBe("zoho");
    expect(s.calls.at(-1)).toBe("reset");
    mark.dispose();
  });

  it("Undo of 'Same as Zoho' writes the custom order again", async () => {
    const s = fakeStages("a", "b", "c");
    const u = stack();
    const mark = createActionRunner(u.host);
    await mark.run(
      stageOrderSpec({ api: s, write, kind: "lead", mode: "mirror", before: ["a", "b", "c"], after: null }),
    );
    expect(s.order()).toBe("zoho");
    await u.undo.undo();
    expect(s.order()).toBe("a,b,c");
    mark.dispose();
  });

  it("an Undo after a stage was added or removed keeps the list whole", async () => {
    for (const change of [(s: any) => s.add("n"), (s: any) => s.remove("c")]) {
      const s = fakeStages("a", "b", "c");
      const u = stack();
      const mark = createActionRunner(u.host);
      await mark.run(move(s, "native", ["a", "b", "c"]));
      change(s);
      await mark.undo();
      expect(mark.get().phase).not.toBe("failed");
      expect(["a,b,c,n", "a,b"]).toContain(s.order());
      mark.dispose();
    }
  });

  it("a failure rolls the rows back, shows words and records no Undo", async () => {
    const s = fakeStages("a", "b", "c");
    s.fail.order = new TypeError("x is not a function");
    const u = stack();
    const mark = createActionRunner(u.host);
    const shown: string[] = [];
    await mark.run({
      ...stageOrderSpec({
        api: s, write, kind: "deal", mode: "native", before: ["a", "b", "c"], after: ["b", "a", "c"],
        optimistic: { apply: () => shown.push("apply"), rollback: () => shown.push("back") },
      }),
    });
    expect(shown).toEqual(["apply", "back"]);
    expect(mark.get()).toMatchObject({ phase: "failed", error: ORDER_FAILED, canUndo: false });
    expect(u.size()).toBe(0);
    mark.dispose();
  });
});

describe("the lost reason order", () => {
  const drag = (r: ReturnType<typeof fakeReasons>) =>
    reasonOrderSpec({
      api: r,
      write,
      before: ["a", "b", "c"],
      after: ["c", "a", "b"],
      patches: [{ id: "c", position: 0 }, { id: "a", position: 10 }, { id: "b", position: 20 }],
    });

  it("saves the patches, and Undo puts the stored order back", async () => {
    const r = fakeReasons(A, B, C);
    const mark = createActionRunner(stack().host);
    await mark.run(drag(r));
    expect(r.order()).toBe("c,a,b");
    await mark.undo();
    expect(r.order()).toBe("a,b,c");
    mark.dispose();
  });

  it("Undo keeps a reason that was added and skips one that was removed", async () => {
    const r = fakeReasons(A, B, C);
    const mark = createActionRunner(stack().host);
    await mark.run(drag(r));
    r.remove("b");
    r.add({ id: "n", label: "New", position: 30 });
    await mark.undo();
    expect(mark.get().phase).not.toBe("failed");
    // "n" follows "a" now, so it follows "a" after the Undo.
    expect(r.order()).toBe("a,n,c");
    mark.dispose();
  });

  it("a failed patch fails the mark with its words", async () => {
    const r = fakeReasons(A, B, C);
    r.fail.patch = new Error("Only a CRM admin changes this.");
    const mark = createActionRunner(stack().host);
    await mark.run(drag(r));
    expect(mark.get()).toMatchObject({ phase: "failed", error: "Only a CRM admin changes this." });
    mark.dispose();
  });
});

describe("the Hidden box and the rename", () => {
  it("Undo writes the STORED value, and a second Undo changes nothing", async () => {
    const r = fakeReasons(A);
    const u = stack();
    const mark = createActionRunner(u.host);
    const spec = reasonHideSpec({ api: r, write, reason: A, hidden: true });
    await mark.run(spec);
    expect(r.get("a").hidden).toBe(true);
    const entry = (spec.undo as () => UndoEntry)();
    await entry.undo();
    await entry.undo();
    expect(r.get("a").hidden).toBe(false);
    mark.dispose();
  });

  it("a failed Hidden save shows its words", async () => {
    const r = fakeReasons(A);
    r.fail.patch = new Error("HTTP 500");
    const mark = createActionRunner(stack().host);
    await mark.run(reasonHideSpec({ api: r, write, reason: A, hidden: true }));
    expect(mark.get()).toMatchObject({ phase: "failed", error: HIDE_FAILED });
    mark.dispose();
  });

  it("a rename saves, clears the draft only when it lands, and Undo gives the old name", async () => {
    const r = fakeReasons(A);
    const u = stack();
    const mark = createActionRunner(u.host);
    let cleared = 0;
    const spec = () => reasonRenameSpec({ api: r, write, reason: A, label: "Cost", onSaved: () => void cleared++ });
    r.fail.patch = new Error("That name is taken.");
    await mark.run(spec());
    expect(mark.get().error).toBe("That name is taken.");
    expect(cleared).toBe(0);
    r.fail.patch = undefined;
    await mark.run(spec());
    expect([r.get("a").label, cleared]).toEqual(["Cost", 1]);
    await u.undo.undo();
    expect(r.get("a").label).toBe("Price");
    mark.dispose();
  });

  it("each spec records nothing after a section change", async () => {
    const s = fakeStages("a", "b");
    const r = fakeReasons(A, B);
    const specs = [
      () => stageOrderSpec({ api: s, write, kind: "deal", mode: "native", before: ["a", "b"], after: ["b", "a"] }),
      () => reasonOrderSpec({ api: r, write, before: ["a", "b"], after: ["b", "a"], patches: [] }),
      () => reasonHideSpec({ api: r, write, reason: A, hidden: true }),
      () => reasonRenameSpec({ api: r, write, reason: A, label: "Cost" }),
    ];
    for (const make of specs) {
      claimCrmScope(crmUndoScope("settings", "stages"));
      const u = stack();
      const mark = createActionRunner(u.host);
      const running = mark.run(make());
      leaveCrm(() => {});
      expect((await running).status).toBe("done");
      expect(u.size()).toBe(0);
      mark.dispose();
    }
  });
});

describe("settingsWrite of the store", () => {
  const original = globalThis.fetch;
  afterEach(() => {
    globalThis.fetch = original;
    useCrmStore.setState({ error: null, saving: false });
  });
  const offline = () => {
    globalThis.fetch = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;
  };

  it("holds saving through the re-read, throws and raises no banner on a failed write", async () => {
    offline();
    const states: boolean[] = [];
    await expect(
      useCrmStore.getState().settingsWrite(async () => {
        states.push(useCrmStore.getState().saving);
        throw new Error("no");
      }),
    ).rejects.toThrow("no");
    expect(states).toEqual([true]);
    expect(useCrmStore.getState()).toMatchObject({ saving: false, error: null });
  });

  it("stays 'saving' until the re-read answers, so no click reads the old rows", async () => {
    const during: boolean[] = [];
    globalThis.fetch = (async () => {
      during.push(useCrmStore.getState().saving);
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    }) as typeof fetch;
    await useCrmStore.getState().settingsWrite(async () => {});
    expect(during).toEqual([true, true, true]);
    expect(useCrmStore.getState().saving).toBe(false);
  });

  it("keeps the banner of a re-read that failed after a good write", async () => {
    offline();
    await useCrmStore.getState().settingsWrite(async () => {});
    expect(useCrmStore.getState().error).not.toBeNull();
  });
});
