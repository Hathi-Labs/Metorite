// CRM-U17b-2b: the screen itself. Each test clicks, drags and types in
// `PipelineSettings`, against a fake gateway, and reads what is drawn.
//
// The runner has no DOM, so a small harness stands in for it:
// - `useState` keeps its cells between two draws (by call order), so a draw
//   after an act shows the new state.
// - `useAction` is the REAL runner and the REAL undo stack, one per call.
// - the JSX runtime records the props of each element, so a test calls the
//   handler that the screen gave to it. `SaveMark` records its `action`.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({
  cells: [] as unknown[],
  at: 0,
  runners: [] as any[],
  runnerAt: 0,
  marks: [] as any[],
  nodes: [] as { type: any; props: any }[],
  stack: null as any,
  toasts: [] as unknown[],
}));

vi.mock("react", async (load) => {
  const real = await load<typeof import("react")>();
  const useState = (initial: unknown) => {
    const i = h.at++;
    if (!(i in h.cells)) h.cells[i] = typeof initial === "function" ? (initial as () => unknown)() : initial;
    const set = (next: unknown) => {
      h.cells[i] = typeof next === "function" ? (next as (v: unknown) => unknown)(h.cells[i]) : next;
    };
    return [h.cells[i], set];
  };
  return { ...real, default: { ...real, useState }, useState };
});

for (const runtime of ["react/jsx-runtime", "react/jsx-dev-runtime"]) {
  vi.doMock(runtime, async () => {
    const real: any = await vi.importActual(runtime);
    const wrap = (make: any) =>
      make &&
      ((type: any, props: any, ...rest: any[]) => {
        h.nodes.push({ type, props });
        return make(type, props, ...rest);
      });
    return { ...real, jsx: wrap(real.jsx), jsxs: wrap(real.jsxs), jsxDEV: wrap(real.jsxDEV) };
  });
}

vi.mock("@/lib/useAction", async (load) => {
  const real = await load<typeof import("@/lib/useAction")>();
  return {
    ...real,
    useAction: () => {
      const i = h.runnerAt++;
      const runner = (h.runners[i] ??= real.createActionRunner(h.stack.host));
      return { ...runner.get(), done: false, run: runner.run, retry: runner.retry, undo: runner.undo };
    },
  };
});

vi.mock("@/components/ui/SaveMark", async (load) => {
  const real = await load<typeof import("@/components/ui/SaveMark")>();
  return {
    ...real,
    default: (props: any) => {
      h.marks.push(props);
      return real.default(props);
    },
  };
});

vi.mock("@/components/ui/Toast", async (load) => ({
  ...(await load<object>()),
  useToast: () => ({ show: (t: unknown) => h.toasts.push(t), dismiss: () => {} }),
}));

vi.mock("../lib/store", async (load) => {
  const real = await load<typeof import("../lib/store")>();
  const hook: any = (select: (s: unknown) => unknown) => select(real.useCrmStore.getState());
  return { ...real, useCrmStore: Object.assign(hook, real.useCrmStore) };
});

const { EMPTY_UNDO, createUndoRunner, record } = await import("@/lib/undo");
const { useCrmStore } = await import("../lib/store");
const { claimCrmScope, crmUndoScope } = await import("../lib/undoScope");
const { headMarkClass, rowMarkClass } = await import("../lib/pipelineSaves");
const { default: PipelineSettings } = await import("./PipelineSettings");

function undoStack() {
  let s = EMPTY_UNDO;
  const undo = createUndoRunner({ read: () => s, write: (next) => void (s = next), busy: () => {} });
  return { undo, host: { record: (e: any) => void (s = record(s, e)), undoEntry: undo.undoEntry } };
}

// ── The fake gateway ──────────────────────────────────────────────────────

const server = {
  deal: [] as any[],
  lead: [] as any[],
  reasons: [] as any[],
  writes: [] as string[],
  /** "write" fails each write. "all" fails each request. "reads" fails each GET. */
  fail: null as null | "write" | "all" | "reads",
  hold: null as null | Promise<void>,
};

function reset(adminOrder = false) {
  const stage = (id: string, i: number) => ({
    id, name: id.toUpperCase(), color: "gray", position: i * 10, type: "open", is_default: false, admin_order: adminOrder,
  });
  server.deal = ["a", "b", "c"].map(stage);
  server.lead = ["x", "y"].map(stage);
  server.reasons = ["Price", "Timing", "Scope"].map((label, i) => ({ id: `r${i}`, label, position: i * 10, hidden: false }));
  server.writes = [];
  server.fail = server.hold = null;
}

const answer = (status: number, body: unknown) =>
  ({ ok: status < 300, status, json: async () => body, text: async () => JSON.stringify(body) }) as Response;

async function gateway(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const method = init?.method ?? "GET";
  const path = String(input).replace("/api/crm/", "");
  const body = init?.body ? JSON.parse(String(init.body)) : null;
  if (method !== "GET") server.writes.push(`${method} ${path}${body ? ` ${JSON.stringify(body)}` : ""}`);
  if (server.hold && method !== "GET") await server.hold;
  if (server.fail === "all" || (server.fail === "write" && method !== "GET") || (server.fail === "reads" && method === "GET")) {
    return answer(500, { detail: "Internal Server Error" });
  }
  const order = /^statuses\/(deal|lead)\/order(\/reset)?$/.exec(path);
  if (order) {
    const kind = order[1] as "deal" | "lead";
    if (order[2]) server[kind] = server[kind].map((s) => ({ ...s, admin_order: false }));
    else {
      server[kind] = body.ids.map((id: string, i: number) => ({
        ...server[kind].find((s) => s.id === id), position: i * 10, admin_order: true,
      }));
    }
    return answer(200, server[kind]);
  }
  const reason = /^lost-reasons\/(\w+)$/.exec(path);
  if (reason) {
    server.reasons = server.reasons.map((r) => (r.id === reason[1] ? { ...r, ...body } : r));
    return answer(200, {});
  }
  if (path.startsWith("statuses/deal")) return answer(200, server.deal.map((s) => ({ ...s })));
  if (path.startsWith("statuses/lead")) return answer(200, server.lead.map((s) => ({ ...s })));
  return answer(200, server.reasons.map((r) => ({ ...r })));
}

// ── The screen ────────────────────────────────────────────────────────────

let section = "stages";
let mirror = false;
let otherWrite = false;
let html = "";

function draw(): string {
  h.at = h.runnerAt = 0;
  h.marks = [];
  h.nodes = [];
  const store = useCrmStore.getState();
  const noop = async () => true;
  html = renderToStaticMarkup(
    createElement(PipelineSettings, {
      section: section as never,
      readOnly: mirror,
      showAdminCards: mirror,
      dealStatuses: store.dealStatuses,
      leadStatuses: store.leadStatuses,
      lostReasons: store.lostReasons,
      saving: otherWrite,
      onSaveStatus: noop,
      onRemoveStatus: noop,
      onSaveLostReason: noop,
      onRemoveLostReason: noop,
    }),
  );
  return html;
}

async function open(name: string, opts: { mirror?: boolean; adminOrder?: boolean } = {}) {
  reset(opts.adminOrder);
  section = name;
  mirror = opts.mirror ?? false;
  await useCrmStore.getState().loadVocabulary();
  draw();
}

/** Wait for the write, the re-read and the mark, then draw again. */
async function settle() {
  await new Promise((r) => setTimeout(r, 20));
  draw();
}

const props = (match: (p: any, type: any) => boolean) => h.nodes.filter((n) => n.props && match(n.props, n.type)).map((n) => n.props);
const arrows = (label: string) => props((p, t) => typeof t !== "string" && p["aria-label"] === label);
const rows = () => props((p, t) => t === "li" && typeof p.onDrop === "function");
const grips = () => props((p, t) => t === "span" && typeof p.onDragStart === "function");
const boxes = () => props((p, t) => typeof t !== "string" && "checked" in p && p.size === "sm");
const names = () => props((p, t) => typeof t !== "string" && String(p["aria-label"] ?? "").startsWith("Name of "));
const tabs = () => props((p) => typeof p.onTabChange === "function")[0];
const stageNames = () => [...html.matchAll(/aria-label="Edit (\w+)"/g)].map((m) => m[1]).join();
const press = () => ({ preventDefault: () => {} });
const dragStart = () => ({ dataTransfer: { setData: () => {}, effectAllowed: "" } });

/** Click the Undo of the mark at `index`, through the props that `SaveMark` got. */
async function markUndo(index: number) {
  const { action } = h.marks[index];
  expect(action.canUndo).toBe(true);
  expect(html).toContain(">Undo<");
  await action.undo();
  await settle();
}

async function drag(from: number, to: number) {
  grips()[from].onDragStart(dragStart());
  draw();
  rows()[to].onDrop(press());
  await settle();
}

beforeEach(() => {
  h.cells = [];
  h.runners = [];
  h.toasts = [];
  h.stack = undoStack();
  otherWrite = false;
  claimCrmScope(crmUndoScope("settings", "stages"));
  vi.stubGlobal("fetch", gateway);
});
afterEach(() => {
  for (const r of h.runners) r.dispose();
  // No settings control raises a toast, and none raises the page banner.
  expect(h.toasts).toEqual([]);
  vi.unstubAllGlobals();
  useCrmStore.setState({ error: null, saving: false, settingsDrafts: {}, dealStatuses: [], leadStatuses: [], lostReasons: [] });
});

const ids = (list: string) => `PUT statuses/deal/order {"ids":${JSON.stringify(list.split(""))}}`;

describe("the stage order on screen", () => {
  it("an arrow saves, and the mark Undo puts the stored order back", async () => {
    await open("stages");
    arrows("Move down")[0].onClick();
    await settle();
    expect(server.writes).toEqual([ids("bac")]);
    expect(stageNames()).toBe("B,A,C");
    await markUndo(0);
    expect(server.writes.at(-1)).toBe(ids("abc"));
    expect(stageNames()).toBe("A,B,C");
  });

  it("in Mirror with no saved order, Undo gives the Zoho order back", async () => {
    await open("stages", { mirror: true });
    arrows("Move down")[0].onClick();
    await settle();
    await markUndo(0);
    expect(server.writes.at(-1)).toBe("POST statuses/deal/order/reset");
  });

  it("in Mirror with a saved order, Undo writes that order", async () => {
    await open("stages", { mirror: true, adminOrder: true });
    arrows("Move down")[0].onClick();
    await settle();
    await markUndo(0);
    expect(server.writes.at(-1)).toBe(ids("abc"));
  });

  it("'Custom' saves the order on screen, and Undo gives the Zoho order back", async () => {
    await open("stages", { mirror: true });
    tabs().onTabChange("custom");
    await settle();
    expect(server.writes).toEqual([ids("abc")]);
    await markUndo(0);
    expect(server.writes.at(-1)).toBe("POST statuses/deal/order/reset");
  });

  it("a drag saves", async () => {
    await open("stages");
    await drag(0, 2);
    expect(server.writes).toEqual([ids("bca")]);
  });

  it("'Same as Zoho' asks, saves, shows its mark and offers Undo", async () => {
    await open("stages", { mirror: true, adminOrder: true });
    tabs().onTabChange("zoho");
    draw();
    expect(server.writes).toEqual([]);
    await props((p) => p.confirmLabel === "Use the Zoho order")[0].onConfirm();
    await settle();
    expect(server.writes).toEqual(["POST statuses/deal/order/reset"]);
    expect(html).toContain("Saved ✓");
    await markUndo(0);
    expect(server.writes.at(-1)).toBe(ids("abc"));
  });

  it("shows the new order while the write runs, with the controls off", async () => {
    await open("stages", { mirror: true });
    let release = () => {};
    server.hold = new Promise((r) => (release = r));
    arrows("Move down")[0].onClick();
    draw();
    expect(stageNames()).toBe("B,A,C");
    expect(arrows("Move down").every((a) => a.disabled)).toBe(true);
    expect(html).toContain('<fieldset disabled=""');
    release();
    await settle();
    expect(arrows("Move down")[0].disabled).toBe(false);
  });

  it("a failed save rolls the rows back, also with no re-read", async () => {
    await open("stages");
    server.fail = "all";
    arrows("Move down")[0].onClick();
    await settle();
    expect(stageNames()).toBe("A,B,C");
    expect(html).toContain("The order did not save. Try again.");
  });

  it("a failed save sets no page banner", async () => {
    await open("stages");
    server.fail = "write";
    arrows("Move down")[0].onClick();
    await settle();
    expect(useCrmStore.getState().error).toBeNull();
  });

  it("a drop while another write runs sends nothing", async () => {
    await open("stages");
    otherWrite = true;
    draw();
    await drag(0, 2);
    expect(server.writes).toEqual([]);
  });

  it("after a failed re-read, the next Undo puts back what was written", async () => {
    await open("stages", { mirror: true });
    server.fail = "reads";
    arrows("Move down")[0].onClick();
    await settle();
    expect(stageNames()).toBe("B,A,C");
    arrows("Move down")[1].onClick();
    await settle();
    server.fail = null;
    await markUndo(0);
    expect(server.writes.at(-1)).toBe(ids("bac"));
  });
});

describe("the lost reasons on screen", () => {
  // Mark 0 is the order mark. Each row follows.
  const patch = (id: string, body: object) => `PATCH lost-reasons/${id} ${JSON.stringify(body)}`;
  const order = () => [...server.reasons].sort((a, b) => a.position - b.position).map((r) => r.label).join();

  // The heights themselves are measured in the browser. This holds the classes.
  it("below sm, a row mark takes its own line only when it failed", () => {
    for (const phase of ["idle", "running", "done"]) {
      expect(rowMarkClass(phase), phase).toContain("max-sm:absolute");
      expect(rowMarkClass(phase), phase).not.toContain("w-full");
    }
    expect(rowMarkClass("idle")).toContain("max-sm:pointer-events-none");
    expect(rowMarkClass("done")).not.toContain("pointer-events-none");
    expect(rowMarkClass("failed")).toBe("w-full sm:w-32");
  });

  it("below sm, a list mark takes its own line only when it failed", async () => {
    expect(headMarkClass("idle")).toContain("max-sm:absolute");
    expect(headMarkClass("done")).toContain("max-sm:absolute");
    expect(headMarkClass("failed")).not.toContain("absolute");
    await open("lost-reasons");
    expect(h.marks[0].className).toBe(headMarkClass("idle"));
    expect(h.marks[1].className).toBe(rowMarkClass("idle"));
  });

  it("draws one mark for the order and one for each row", async () => {
    await open("lost-reasons");
    expect(h.marks).toHaveLength(4);
    expect(html.match(/data-save-mark=/g)).toHaveLength(4);
  });

  it("a drag saves, and the mark Undo puts the stored order back", async () => {
    await open("lost-reasons");
    await drag(0, 2);
    expect(order()).toBe("Timing,Scope,Price");
    await markUndo(0);
    expect(order()).toBe("Price,Timing,Scope");
  });

  it("a failed drag rolls the rows back, also with no re-read", async () => {
    await open("lost-reasons");
    server.fail = "all";
    await drag(0, 2);
    expect(names().map((n) => n.value)).toEqual(["Price", "Timing", "Scope"]);
    expect(h.marks[0].action.phase).toBe("failed");
  });

  it("a drop while a write runs sends nothing, and the controls are off", async () => {
    await open("lost-reasons");
    let release = () => {};
    server.hold = new Promise((r) => (release = r));
    await drag(0, 2);
    const sent = server.writes.length;
    expect(grips()).toHaveLength(3);
    expect(grips().every((g) => g.draggable === false)).toBe(true);
    await drag(1, 2);
    expect(server.writes).toHaveLength(sent);
    release();
    await settle();
  });

  it("a drop while another row or list writes sends nothing", async () => {
    await open("lost-reasons");
    otherWrite = true;
    draw();
    await drag(0, 2);
    expect(server.writes).toEqual([]);
  });

  it("after a failed re-read, the Undo of a second drag puts back the first", async () => {
    await open("lost-reasons");
    server.fail = "reads";
    await drag(0, 2);
    await drag(0, 2);
    server.fail = null;
    await markUndo(0);
    expect(order()).toBe("Timing,Scope,Price");
  });

  for (const isMirror of [false, true]) {
    const where = isMirror ? "Mirror" : "Native";
    const first = isMirror ? 0 : 1;

    it(`${where}: a Hidden box moves at once, saves, and Undo writes the stored value`, async () => {
      await open("lost-reasons", { mirror: isMirror });
      let release = () => {};
      server.hold = new Promise((r) => (release = r));
      boxes()[0].onChange({ target: { checked: true } });
      draw();
      expect(boxes()[0].checked).toBe(true);
      // The pending hold and `saving` aside, the running act alone turns it off.
      expect(boxes()[0].disabled).toBe(true);
      expect(boxes()[1].disabled).toBe(false);
      release();
      await settle();
      expect(server.writes).toEqual([patch("r0", { hidden: true })]);
      await markUndo(first);
      expect(server.writes.at(-1)).toBe(patch("r0", { hidden: false }));
      expect(boxes()[0].checked).toBe(false);
    });

    it(`${where}: a failed Hidden save puts the box back, with its reason`, async () => {
      await open("lost-reasons", { mirror: isMirror });
      server.fail = "all";
      boxes()[0].onChange({ target: { checked: true } });
      await settle();
      expect(boxes()[0].checked).toBe(false);
      expect(h.marks[first].action.error).toBe("The change did not save. Try again.");
    });

    it(`${where}: after a failed re-read, the next Undo puts back what was written`, async () => {
      await open("lost-reasons", { mirror: isMirror });
      server.fail = "reads";
      boxes()[0].onChange({ target: { checked: true } });
      await settle();
      boxes()[0].onChange({ target: { checked: false } });
      await settle();
      server.fail = null;
      await markUndo(first);
      expect(server.writes.at(-1)).toBe(patch("r0", { hidden: true }));
    });
  }

  const type = async (text: string) => {
    names()[0].onChange({ target: { value: text } });
    draw();
    arrows("Save")[0].onClick();
    await settle();
  };

  it("a rename saves, drops its draft, and the mark Undo gives the old name", async () => {
    await open("lost-reasons");
    await type("Cost");
    expect(server.writes).toEqual([patch("r0", { label: "Cost" })]);
    expect(useCrmStore.getState().settingsDrafts).toEqual({});
    await markUndo(1);
    expect(server.reasons[0].label).toBe("Price");
  });

  it("after a failed re-read, the Undo of a second rename gives the first name", async () => {
    await open("lost-reasons");
    server.fail = "reads";
    await type("Cost");
    await type("Budget");
    server.fail = null;
    await markUndo(1);
    expect(server.reasons[0].label).toBe("Cost");
  });

  it("the name box is read-only while its save runs, and so is Save", async () => {
    await open("lost-reasons");
    let release = () => {};
    server.hold = new Promise((r) => (release = r));
    await type("Cost");
    expect(names()[0].readOnly).toBe(true);
    expect(arrows("Save")[0].disabled).toBe(true);
    expect(names()[1].readOnly).toBe(false);
    release();
    await settle();
    expect(names()[0].readOnly).toBe(false);
  });

  it("a failed rename keeps the text, also when the re-read brings another name", async () => {
    await open("lost-reasons");
    server.fail = "write";
    server.reasons[0].label = "Pricing";
    await type("Cost");
    expect(names()[0].value).toBe("Cost");
    expect(h.marks[1].action.error).toBe("The name did not save. Try again.");
  });

  it("Try again saves the text on screen, not the old text", async () => {
    await open("lost-reasons");
    server.fail = "write";
    await type("Cost");
    server.fail = null;
    names()[0].onChange({ target: { value: "Budget" } });
    draw();
    h.marks[1].action.retry();
    await settle();
    expect(server.reasons[0].label).toBe("Budget");
  });
});
