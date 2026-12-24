// CRM-U17b-2c: the three cards on screen. Each test clicks, drags and picks in
// the real card, against a fake gateway, and reads what is drawn.
//
// The runner has no DOM, so a small renderer stands in for React. It calls
// each component, and it keeps the hooks of each one by its place in the tree.
// `useAction` is the REAL runner over the real undo stack. The shared controls
// (`Button`, `SelectButton`, `Checkbox`, `Tabs`, the dialogs) are plain
// stand-ins that hand their props to the tree.
import { readFileSync } from "node:fs";
import { Fragment, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({
  hooks: new Map<string, unknown[]>(),
  path: "",
  at: 0,
  effects: [] as { key: string; run: () => void; deps: unknown[] | undefined }[],
  stack: null as any,
  toasts: [] as unknown[],
}));

vi.mock("react", async (load) => {
  const real = await load<typeof import("react")>();
  const cell = (init: () => unknown) => {
    const cells = h.hooks.get(h.path) ?? [];
    h.hooks.set(h.path, cells);
    const i = h.at++;
    if (!(i in cells)) cells[i] = init();
    return { cells, i };
  };
  const useState = (initial: unknown) => {
    const { cells, i } = cell(() => (typeof initial === "function" ? (initial as () => unknown)() : initial));
    const set = (next: unknown) => {
      cells[i] = typeof next === "function" ? (next as (v: unknown) => unknown)(cells[i]) : next;
    };
    return [cells[i], set];
  };
  const useRef = (initial: unknown) => {
    const { cells, i } = cell(() => ({ current: initial }));
    return cells[i];
  };
  const useEffect = (run: () => void, deps?: unknown[]) => {
    h.effects.push({ key: `${h.path}#${h.at++}`, run, deps });
  };
  const hooks = { useState, useRef, useEffect, useCallback: (f: unknown) => f, useId: () => h.path };
  return { ...real, default: { ...real, ...hooks }, ...hooks };
});

vi.mock("@/lib/useAction", async (load) => {
  const real = await load<typeof import("@/lib/useAction")>();
  const { useState } = await import("react");
  return {
    ...real,
    useAction: () => {
      const [runner] = useState(() => real.createActionRunner(h.stack.host));
      return { ...runner.get(), done: false, run: runner.run, retry: runner.retry, undo: runner.undo };
    },
  };
});

vi.mock("@/components/UndoProvider", () => ({ useUndo: () => ({ ...h.stack.host, clear: h.stack.clear }) }));
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: (t: unknown) => h.toasts.push(t) }) }));
vi.mock("@/components/ui/Button", () => ({
  default: ({ children, loading, icon, variant, size, layout, ...props }: any) =>
    createElement("button", props, children),
}));
vi.mock("@/components/ui/Checkbox", () => ({ default: (p: any) => createElement("x-box", p) }));
vi.mock("@/components/ui/SelectButton", () => ({ default: (p: any) => createElement("x-select", p) }));
vi.mock("@/components/Tabs", () => ({ default: (p: any) => createElement("x-tabs", p) }));
vi.mock("@/components/ui/ConfirmDialog", () => ({
  default: (p: any) => (p.open ? createElement("x-confirm", p) : null),
}));
vi.mock("@/components/Icon", () => ({ default: () => null }));
vi.mock("@/components/ui/Badge", () => ({ default: (p: any) => createElement("span", null, p.children) }));
vi.mock("@/components/ui/ProgressBar", () => ({ default: () => null }));
vi.mock("@/components/ui/Skeleton", () => ({ Skeleton: () => null, SkeletonRows: () => null }));
vi.mock("@/components/ui/Collapsible", () => ({ CollapsibleSection: () => null }));
vi.mock("./FieldStudioFieldDialog", () => ({ default: (p: any) => createElement("x-field-dialog", p) }));
vi.mock("./FieldStudioSectionDialog", () => ({ default: () => null }));
vi.mock("./SettingsCards", () => ({
  Card: ({ title, children }: any) => createElement("section", null, createElement("h2", null, title), children),
}));

// The reads go through the real cache, with no effect and no focus listener.
vi.mock("@/lib/useCachedResource", async () => {
  const cache = await import("@/lib/dataCache");
  return {
    useCachedResource: (key: string, fetcher: () => Promise<unknown>) => {
      const refresh = () => {
        readers.set(key, fetcher);
        void fetcher().then((data) => cache.put(key, data), () => {});
      };
      readers.set(key, fetcher);
      return { data: cache.peek(key)?.data, loading: !cache.peek(key), error: null, refresh };
    },
  };
});
const readers = new Map<string, () => Promise<unknown>>();
const rereadAll = () => {
  for (const [key, fetcher] of readers) void fetcher().then((data) => cache.put(key, data), () => {});
};

vi.mock("../lib/useCrmMode", async () => {
  const api = await import("../lib/api");
  const { useCachedResource } = await import("@/lib/useCachedResource");
  return {
    invalidateCrmMode: () => rereadAll(),
    readFieldLayout: (entity: any) => api.getFieldLayout(entity),
    useSyncHealth: () => {
      const res = useCachedResource("health", api.getSyncHealth);
      return { health: res.data ?? null, loading: res.loading, refresh: res.refresh };
    },
    useFieldLayout: (entity: any) => {
      const res = useCachedResource(`layout:${entity}`, () => api.getFieldLayout(entity));
      return { layout: res.data ?? null, error: null, loading: res.loading, refresh: res.refresh };
    },
  };
});

const cache = await import("@/lib/dataCache");
const { EMPTY_UNDO, createUndoRunner, record } = await import("@/lib/undo");
const { claimCrmScope, crmUndoScope } = await import("../lib/undoScope");
const { restoreLayout, restoredLayout, withHeld } = await import("../lib/cardSaves");
const { markLineClass } = await import("../lib/pipelineSaves");
const { default: ConvertMappingCard } = await import("./ConvertMappingCard");
const { default: SyncHealthCard, SyncHealthCardView } = await import("./SyncHealthCard");
const { default: FieldStudio } = await import("./FieldStudio");

function undoStack() {
  let s = EMPTY_UNDO;
  const runner = createUndoRunner({ read: () => s, write: (next) => void (s = next), busy: () => {} });
  return {
    ctrlZ: () => runner.undo().catch(() => {}),
    ctrlY: () => runner.redo().catch(() => {}),
    size: () => s.past.length,
    clear: () => void (s = EMPTY_UNDO),
    host: { record: (e: any) => void (s = record(s, e)), undoEntry: runner.undoEntry },
  };
}

// ── The renderer ──────────────────────────────────────────────────────────

type Node = { tag: string; props: any; kids: (Node | string)[] };

let screen: Node;
let card: () => any;
let scrolls: string[] = [];
const ran = new Map<string, string>();

function render(el: any, path: string, out: (Node | string)[]): void {
  if (el === null || el === undefined || typeof el === "boolean") return;
  if (typeof el === "string" || typeof el === "number") return void out.push(String(el));
  if (Array.isArray(el)) return el.forEach((c, i) => render(c, `${path}/${c?.key ?? i}`, out));
  const { type, props } = el;
  if (type === Fragment) return render(props.children, `${path}/f`, out);
  if (typeof type === "function") {
    const here = `${path}/${el.key ?? ""}:${type.name}`;
    h.path = here;
    h.at = 0;
    return render(type(props), here, out);
  }
  const node: Node = { tag: type, props, kids: [] };
  const ref = el.ref ?? props.ref;
  if (ref) ref.current = { scrollIntoView: () => scrolls.push(props["data-mark-line"]) };
  out.push(node);
  render(props.children, `${path}/${el.key ?? ""}.${type}`, node.kids);
}

function draw(): void {
  h.effects = [];
  const root: Node = { tag: "root", props: {}, kids: [] };
  render(createElement(card as any), "", root.kids);
  screen = root;
  for (const e of h.effects) {
    const deps = JSON.stringify(e.deps);
    if (ran.get(e.key) === deps) continue;
    ran.set(e.key, deps);
    if (String(e.run).includes("revealFailedMark")) e.run();
  }
}

const all = (match: (n: Node) => boolean, from: Node = screen): Node[] => [
  ...(match(from) ? [from] : []),
  ...from.kids.flatMap((k) => (typeof k === "string" ? [] : all(match, k))),
];
const text = (n: Node | string = screen): string => (typeof n === "string" ? n : n.kids.map(text).join(""));
const tag = (name: string) => all((n) => n.tag === name).map((n) => n.props);
const labelled = (label: string) => all((n) => n.props["aria-label"] === label)[0]?.props;
const buttons = (words: string, from: Node = screen) => all((n) => n.tag === "button" && text(n) === words, from);
const marks = (from: Node = screen) => all((n) => "data-save-mark" in n.props, from);
const shownMarks = () => marks().filter((m) => m.props["data-save-mark"] !== "none").map(text);
const lines = () => all((n) => "data-mark-line" in n.props);

async function settle(): Promise<void> {
  for (let i = 0; i < 3; i++) {
    await new Promise((r) => setTimeout(r, 15));
    draw();
  }
}

async function press(words: "Undo" | "Try again") {
  const found = buttons(words);
  expect(found, `${words} in "${shownMarks().join("|")}"`).toHaveLength(1);
  found[0].props.onClick({ currentTarget: { ownerDocument: { activeElement: null } } });
  await settle();
}

// ── The fake gateway ──────────────────────────────────────────────────────

const server = {
  writes: [] as string[],
  fail: null as null | "write" | "all" | "reads" | "forbid",
  hold: null as null | Promise<void>,
  /** Each GET fails once this many writes landed. */
  readsFailAfter: Infinity,
  map: {} as Record<string, any>,
  /** A lead field that another admin removed. */
  gone: "",
  holds: {} as Record<string, any>,
  sections: [] as any[],
  fields: [] as any[],
};

const SEC = "s1";
const field = (key: string, position: number, over: object = {}) => ({
  key, label: key.toUpperCase(), type: "text", options: null, position, visible: true,
  source: "native", api_name: null, section_id: null, is_system: false, retired: false, ...over,
});

function reset(): void {
  server.writes = [];
  server.fail = server.hold = null;
  server.readsFailAfter = Infinity;
  server.holds = {};
  server.map = {};
  server.gone = "";
  server.sections = [{ id: SEC, label: "Extra", position: 0 }];
  server.fields = [field("a", 0), field("b", 1), field("old", 2, { retired: true }), field("c", 3, { section_id: SEC })];
}

function mapping() {
  const cell = (id: string) => {
    const row = server.map[id];
    if (!row) return { target_key: null, reason: "auto", problem: null, choices: ["t1", "t2"] };
    if (row.skip) return { target_key: null, reason: "skip", problem: null, choices: ["t1", "t2"] };
    const problem = row.target_key === "gone" ? "target_missing" : null;
    return { target_key: row.target_key, reason: "explicit", problem, choices: ["t1", "t2"] };
  };
  const of = (key: string) => ({
    key, label: key.toUpperCase(), type: "text",
    mapping: { contact: cell(`${key}.contact`), company: cell(`${key}.company`), deal: cell(`${key}.deal`) },
  });
  const targets = [{ key: "t1", label: "T1", type: "text", retired: false }, { key: "t2", label: "T2", type: "text", retired: false }];
  return { fields: [of("lead1"), of("lead2")].filter((f) => f.key !== server.gone), targets: { contact: targets, company: targets, deal: targets } };
}

function health() {
  const entity = (key: string, count: number) => ({ key, zoho_count: count, ours: 0, last_run: {} });
  return {
    last_run: null, last_success_at: null, next_run_at: null, history: [], running: false,
    entities: [entity("contacts", 5), entity("module:Big", 31000)],
    modules: [{ api_name: "Big", label: "Big", custom: false, api_supported: true, mirrored: true }],
    credits: { budget_24h: 500, used_24h: 1 },
    holds: structuredClone(server.holds),
  };
}

const layout = () => ({
  entity: "leads", sections: structuredClone(server.sections),
  fields: structuredClone([...server.fields].sort((x, y) => x.position - y.position)),
  studio: true, studio_admin: true,
});

const answer = (status: number, body: unknown) =>
  ({ ok: status < 300, status, json: async () => body, text: async () => JSON.stringify(body) }) as Response;

async function gateway(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const method = init?.method ?? "GET";
  const path = String(input).replace("/api/crm/", "").replace("?layout=1", "");
  const body = init?.body ? JSON.parse(String(init.body)) : null;
  if (method !== "GET") server.writes.push(`${method} ${path}${body ? ` ${JSON.stringify(body)}` : ""}`);
  if (server.hold && method !== "GET") await server.hold;
  if (method === "GET" && server.writes.length >= server.readsFailAfter) return answer(500, { detail: "Internal Server Error" });
  if (server.fail === "forbid" && method !== "GET") return answer(403, { detail: "forbidden" });
  if (server.fail === "all" || (server.fail === "write" && method !== "GET") || (server.fail === "reads" && method === "GET")) {
    return answer(500, { detail: "Internal Server Error" });
  }
  if (path === "conversion-mapping") {
    if (method === "PUT") {
      server.map = Object.fromEntries(body.rows.map((r: any) => [`${r.source_key}.${r.target_entity}`, r]));
    }
    return answer(200, mapping());
  }
  if (path === "sync/health") return answer(200, health());
  const hold = /^sync\/modules\/(.+)$/.exec(path);
  if (hold) {
    server.holds[decodeURIComponent(hold[1])] = { held: !body.sync, by: "admin", count: null, at: null };
    return answer(200, { holds: server.holds });
  }
  if (path.startsWith("field-layout/")) {
    body.fields.forEach((f: any, i: number) =>
      Object.assign(server.fields.find((x) => x.key === f.key)!, { position: i, section_id: f.section_id }));
    return answer(200, layout());
  }
  const one = /^fields\/leads\/(\w+)(\/restore)?$/.exec(path);
  if (one) {
    Object.assign(server.fields.find((x) => x.key === one[1])!, { retired: !one[2] });
    return answer(200, {});
  }
  if (path.startsWith("field-sections/")) {
    server.sections = [];
    return answer(200, {});
  }
  return answer(200, layout());
}

async function open(which: () => any, section: string) {
  card = which;
  claimCrmScope(crmUndoScope("settings", section));
  draw();
  rereadAll();
  await settle();
}

beforeEach(() => {
  reset();
  h.hooks.clear();
  h.toasts = [];
  h.stack = undoStack();
  ran.clear();
  scrolls = [];
  readers.clear();
  cache.clearAll();
  vi.stubGlobal("fetch", gateway);
});
afterEach(() => {
  expect(h.toasts).toEqual([]);
  vi.unstubAllGlobals();
});

const gate = () => {
  let release = () => {};
  server.hold = new Promise<void>((r) => (release = r));
  return () => {
    server.hold = null;
    release();
  };
};

/** The write lands after "Saving…" shows, so the mark holds it for 400 ms. */
async function intoTheHold(start: () => void): Promise<void> {
  const release = gate();
  start();
  await new Promise((r) => setTimeout(r, 330));
  release();
  await new Promise((r) => setTimeout(r, 30));
  draw();
  expect(server.writes.length).toBeGreaterThan(0);
}

/** The member leaves the section while the write runs: it records no Undo. */
async function landElsewhere(start: () => void): Promise<void> {
  const release = gate();
  start();
  claimCrmScope(crmUndoScope("settings", "access"));
  release();
  await settle();
  expect(server.writes).toHaveLength(1);
  expect(h.stack.size()).toBe(0);
}

// ── When a lead converts ──────────────────────────────────────────────────

const select = (label: string) => tag("x-select").find((p) => p.label === label)!;
const row = (source: string, entity: string, key: string) => ({ source_key: source, target_entity: entity, target_key: key });
const putMap = (...rows: object[]) => `PUT conversion-mapping ${JSON.stringify({ rows })}`;

async function pick(label: string, value: string) {
  select(label).onChange(value);
  await settle();
}

describe("When a lead converts", () => {
  const start = () => open(ConvertMappingCard, "field-mapping");

  it("a pick saves, shows its mark, and the mark Undo puts the stored choice back", async () => {
    server.map["lead1.deal"] = row("lead1", "deal", "t1");
    await start();
    await pick("LEAD1 to Deal", "t2");
    expect(server.writes).toEqual([putMap(row("lead1", "deal", "t2"))]);
    expect(select("LEAD1 to Deal").value).toBe("t2");
    expect(shownMarks()).toEqual(["Saved ✓Undo"]);
    await press("Undo");
    expect(server.writes.at(-1)).toBe(putMap(row("lead1", "deal", "t1")));
    expect(select("LEAD1 to Deal").value).toBe("t1");
  });

  it("the Undo of an older cell keeps the later change of another cell", async () => {
    await start();
    await pick("LEAD1 to Deal", "t1");
    await pick("LEAD2 to Deal", "t2");
    buttons("Undo")[0].props.onClick({ currentTarget: { ownerDocument: {} } });
    await settle();
    expect(Object.keys(server.map)).toEqual(["lead2.deal"]);
  });

  it("Ctrl+Z and redo work, and the screen follows", async () => {
    await start();
    await pick("LEAD1 to Deal", "t1");
    await h.stack.ctrlZ();
    await settle();
    expect(select("LEAD1 to Deal").value).toBe("_auto");
    await h.stack.ctrlY();
    await settle();
    expect(select("LEAD1 to Deal").value).toBe("t1");
  });

  it("after a failed re-read, the screen shows what was written and the next write keeps it", async () => {
    await start();
    // The write reads the map first, so only the reads after it may fail.
    await pick("LEAD1 to Deal", "t1");
    server.fail = "write";
    await pick("LEAD2 to Deal", "t2");
    expect(select("LEAD1 to Deal").value).toBe("t1");
  });

  it("a failed save keeps the stored choice, shows the reason, scrolls it and retries", async () => {
    await start();
    server.fail = "write";
    await pick("LEAD1 to Deal", "t1");
    expect(select("LEAD1 to Deal").value).toBe("_auto");
    expect(shownMarks()).toEqual(["The change did not save. Try again.Try again"]);
    expect(scrolls).toEqual(["bare"]);
    expect(h.stack.size()).toBe(0);
    server.fail = null;
    await press("Try again");
    expect(select("LEAD1 to Deal").value).toBe("t1");
  });

  it("an Undo of a lead field that is gone says so, and writes nothing", async () => {
    await start();
    await pick("LEAD1 to Deal", "t1");
    server.gone = "lead1";
    await press("Undo");
    expect(server.writes).toHaveLength(1);
    // The refused Undo reads the map again, so the row of that field goes.
    expect(select("LEAD1 to Deal")).toBeUndefined();
  });

  it("a refused save reads the map again", async () => {
    await start();
    server.fail = "write";
    server.map["lead2.deal"] = row("lead2", "deal", "t2");
    await pick("LEAD1 to Deal", "t1");
    expect(select("LEAD2 to Deal").value).toBe("t2");
  });

  it("Set to Auto is off while another cell writes", async () => {
    server.map["lead1.deal"] = row("lead1", "deal", "gone");
    await start();
    const release = gate();
    select("LEAD2 to Deal").onChange("t1");
    await settle();
    expect(buttons("Set to Auto")[0].props.disabled).toBe(true);
    release();
    await settle();
    expect(buttons("Set to Auto")[0].props.disabled).toBe(false);
  });

  it("every select is off while a write or its Undo runs, and sends nothing more", async () => {
    await start();
    let release = gate();
    select("LEAD1 to Deal").onChange("t1");
    await settle();
    expect(tag("x-select").map((p) => p.disabled)).toEqual(Array(6).fill(true));
    select("LEAD2 to Deal").onChange("t2");
    release();
    await settle();
    expect(server.writes).toHaveLength(1);
    expect(select("LEAD1 to Deal").disabled).toBe(false);
    release = gate();
    void h.stack.ctrlZ();
    await settle();
    expect(select("LEAD2 to Deal").disabled).toBe(true);
    release();
    await settle();
  });

  it("a broken target offers no Undo, because the route refuses it as a new row", async () => {
    server.map["lead1.deal"] = row("lead1", "deal", "gone");
    await start();
    buttons("Set to Auto")[0].props.onClick();
    await settle();
    expect(shownMarks()).toEqual(["Saved ✓"]);
    expect(h.stack.size()).toBe(0);
  });

  it("a pick of the same choice sends nothing", async () => {
    await start();
    await pick("LEAD1 to Deal", "_auto");
    expect(server.writes).toEqual([]);
  });

  it("a select stays off while its mark still holds 'Saving…'", async () => {
    await start();
    await intoTheHold(() => select("LEAD1 to Deal").onChange("t1"));
    expect(select("LEAD1 to Deal").disabled).toBe(true);
    await new Promise((r) => setTimeout(r, 450));
  });

  it("a write that lands in another section records no Undo", async () => {
    await start();
    await landElsewhere(() => select("LEAD1 to Deal").onChange("t1"));
  });

  it("each cell has its own mark line, and idle it takes no room", async () => {
    await start();
    expect(lines().map((l) => l.props.className)).toEqual(Array(6).fill("h-0 overflow-hidden sm:justify-end"));
    expect(markLineClass("failed", "bare")).toBe("flex pt-1 scroll-mb-20");
    expect(markLineClass("done", "bare")).toBe("flex pt-1");
  });
});

// ── Sync health ───────────────────────────────────────────────────────────

const box = (name: string) => tag("x-box").find((p) => p["aria-label"] === `Sync ${name}`)!;
const put = (key: string, sync: boolean) => `PUT sync/modules/${encodeURIComponent(key)} {"sync":${sync}}`;
const needs = () => labelled("Needs you");
/** A released entry, as an admin left it: the key has an entry and it syncs. */
const entry = (key: string, held = false) =>
  void (server.holds[key] = { held, by: "admin", count: 5, at: null });

describe("Sync health", () => {
  async function start(details = true) {
    await open(SyncHealthCard, "sync-health");
    if (details) {
      buttons("Show the details")[0].props.onClick();
      draw();
    }
  }
  const toggle = async (name: string, checked: boolean) => {
    box(name).onChange({ currentTarget: { checked } });
    await settle();
  };

  it("a box saves, shows its mark, and Undo writes the stored value", async () => {
    entry("contacts");
    await start();
    await toggle("Contacts", false);
    expect(server.writes).toEqual([put("contacts", false)]);
    expect(box("Contacts").checked).toBe(false);
    expect(shownMarks()).toEqual(["Saved ✓Undo"]);
    await press("Undo");
    expect(server.writes.at(-1)).toBe(put("contacts", true));
    expect(box("Contacts").checked).toBe(true);
  });

  it("a release of a held key offers an Undo that holds it again", async () => {
    entry("contacts", true);
    await start();
    await toggle("Contacts", true);
    await press("Undo");
    expect(server.writes.at(-1)).toBe(put("contacts", false));
    expect(box("Contacts").checked).toBe(false);
  });

  // A key with no entry: an Undo would write a released entry, and the engine
  // would then never hold that large module again. So there is none.
  it("'Pause syncing this' saves with no Undo, and Ctrl+Z writes nothing", async () => {
    await start(false);
    expect(needs()).toBeDefined();
    buttons("Pause syncing this")[0].props.onClick();
    await settle();
    expect(server.writes).toEqual([put("module:Big", false)]);
    expect(shownMarks()).toEqual(["Saved ✓"]);
    expect(h.stack.size()).toBe(0);
    await h.stack.ctrlZ();
    await h.stack.ctrlY();
    await settle();
    expect(server.writes).toHaveLength(1);
    expect(server.holds["module:Big"].held).toBe(true);
  });

  it("the box of a key with no entry offers no Undo, also after Try again", async () => {
    await start();
    server.fail = "write";
    await toggle("Big", false);
    server.fail = null;
    await press("Try again");
    expect(shownMarks()).toEqual(["Saved ✓"]);
    expect(h.stack.size()).toBe(0);
    expect(server.writes.every((w) => w === put("module:Big", false))).toBe(true);
  });

  it("a failed write leaves no entry, so the next click offers no Undo", async () => {
    await start();
    server.fail = "all";
    await toggle("Contacts", false);
    server.fail = null;
    await toggle("Contacts", false);
    expect(shownMarks()).toEqual(["Saved ✓"]);
    expect(h.stack.size()).toBe(0);
  });

  it("the second write of a key has an entry, so it offers Undo, also with no re-read", async () => {
    await start();
    server.fail = "reads";
    await toggle("Contacts", false);
    expect(h.stack.size()).toBe(0);
    await toggle("Contacts", true);
    expect(h.stack.size()).toBe(1);
    await toggle("Contacts", false);
    expect(h.stack.size()).toBe(2);
    await h.stack.ctrlZ();
    await settle();
    expect(server.writes.at(-1)).toBe(put("contacts", true));
  });

  it("Answer opens the questions, and starts no sync run", async () => {
    let answered = 0;
    const alone: string[] = [];
    card = () =>
      createElement(SyncHealthCardView, {
        health: { ...(health() as any), open_questions: 2 },
        onSyncNow: () => {},
        onSyncOnly: (key: string) => void alone.push(key),
        onAnswer: () => void answered++,
      });
    draw();
    buttons("Answer")[0].props.onClick();
    expect([answered, alone]).toEqual([1, []]);
  });

  it("a refusal says its own reason", async () => {
    await start();
    server.fail = "forbid";
    await toggle("Contacts", false);
    expect(shownMarks()).toEqual(["Only an admin can hold a module.Try again"]);
  });

  it("Pause stays off while its mark still holds 'Saving…'", async () => {
    await start(false);
    server.fail = "write";
    await intoTheHold(() => buttons("Pause syncing this")[0].props.onClick());
    expect(buttons("Pause syncing this")[0].props.disabled).toBe(true);
    await new Promise((r) => setTimeout(r, 450));
    draw();
    expect(buttons("Pause syncing this")[0].props.disabled).toBe(false);
  });

  it("a failed Pause keeps its row and button, with the reason", async () => {
    await start(false);
    server.fail = "all";
    buttons("Pause syncing this")[0].props.onClick();
    await settle();
    expect(buttons("Pause syncing this")).toHaveLength(1);
    expect(shownMarks()).toEqual(["The change did not save. Try again.Try again"]);
    expect(scrolls).toEqual(["bare"]);
  });

  it("a failed box save puts the box back, and Try again saves it", async () => {
    entry("contacts");
    await start();
    server.fail = "all";
    await toggle("Contacts", false);
    expect(box("Contacts").checked).toBe(true);
    expect(shownMarks()).toEqual(["The change did not save. Try again.Try again"]);
    server.fail = null;
    await press("Try again");
    expect(box("Contacts").checked).toBe(false);
  });

  it("after a failed re-read, the box keeps what was written, and Undo follows it", async () => {
    await start();
    server.fail = "reads";
    await toggle("Contacts", false);
    expect(box("Contacts").checked).toBe(false);
    await toggle("Contacts", true);
    await press("Undo");
    expect(server.writes.at(-1)).toBe(put("contacts", false));
    expect(box("Contacts").checked).toBe(false);
  });

  it("each hold control is off while a write or its Undo runs", async () => {
    entry("contacts");
    await start();
    let release = gate();
    box("Contacts").onChange({ currentTarget: { checked: false } });
    await settle();
    expect(box("Contacts").checked).toBe(false);
    expect(box("Contacts").disabled).toBe(true);
    expect(box("Big").disabled).toBe(true);
    expect(buttons("Pause syncing this")[0].props.disabled).toBe(true);
    release();
    await settle();
    expect(box("Big").disabled).toBe(false);
    release = gate();
    void h.stack.ctrlZ();
    await settle();
    expect(box("Big").disabled).toBe(true);
    release();
    await settle();
  });

  it("a box stays off while its mark still holds 'Saving…'", async () => {
    await start();
    await intoTheHold(() => box("Contacts").onChange({ currentTarget: { checked: false } }));
    expect(box("Contacts").disabled).toBe(true);
    await new Promise((r) => setTimeout(r, 450));
  });

  it("a write that lands in another section records no Undo", async () => {
    entry("contacts");
    await start();
    await landElsewhere(() => box("Contacts").onChange({ currentTarget: { checked: false } }));
  });

  it("reads the health again after a write, and a new answer wins over the written value", async () => {
    await start();
    server.holds.contacts = { held: false, by: "admin", count: null, at: null };
    await toggle("Contacts", false);
    // Another admin releases it. The next read shows that.
    server.holds.contacts = { held: false, by: "admin", count: 7, at: null };
    rereadAll();
    await settle();
    expect(box("Contacts").checked).toBe(true);
    // The re-read after a write is the card's own: it shows a hold of another admin.
    server.holds["module:Big"] = { held: true, by: "admin", count: null, at: null };
    await toggle("Contacts", false);
    expect(box("Big").checked).toBe(false);
  });

  it("an idle mark row takes no room", async () => {
    await start();
    // The Pause row, then the two table rows. A table mark sits at the end of the Sync box.
    expect(lines().map((l) => l.props.className)).toEqual([
      "h-0 overflow-hidden",
      "h-0 overflow-hidden justify-end",
      "h-0 overflow-hidden justify-end",
    ]);
    const cells = all((n) => n.tag === "td" && n.props.colSpan === 5);
    expect(cells.map((c) => c.props.className)).toEqual(["p-0", "p-0"]);
  });

  it("a written value adds no entry for a key that was never held", () => {
    const base = health() as any;
    expect(withHeld(base, { contacts: false }).holds).toEqual({});
    expect(withHeld(base, { contacts: true }).holds!.contacts.held).toBe(true);
  });
});

// ── The field studio ──────────────────────────────────────────────────────

const Studio = () =>
  createElement(FieldStudio, { entities: [{ slug: "leads", label: "Leads" }, { slug: "deals", label: "Deals" }] });
const names = () => all((n) => String(n.props["aria-label"]).startsWith("Edit ")).map((n) => n.props["aria-label"].slice(5)).join();
const ORDER = (list: string) =>
  `PUT field-layout/leads ${JSON.stringify({
    sections: [SEC],
    fields: list.split("").map((key) => ({ key, section_id: key === "c" ? SEC : null })),
  })}`;
const move = async (label: string) => {
  labelled(label).onClick();
  await settle();
};
const alerts = () => all((n) => n.props.role === "alert");

describe("the field studio", () => {
  const start = () => open(Studio, "fields");

  it("a move saves, shows its mark, and Undo writes the stored order", async () => {
    await start();
    await move("Move A down");
    expect(server.writes).toEqual([ORDER("bac")]);
    expect(names()).toBe("B,A,C");
    expect(shownMarks()).toEqual(["Saved ✓Undo"]);
    await press("Undo");
    expect(server.writes.at(-1)).toBe(ORDER("abc"));
    expect(names()).toBe("A,B,C");
  });

  it("Ctrl+Z undoes a move and redo repeats it", async () => {
    await start();
    await move("Move A down");
    await h.stack.ctrlZ();
    await settle();
    expect(names()).toBe("A,B,C");
    await h.stack.ctrlY();
    await settle();
    expect(names()).toBe("B,A,C");
  });

  it("a failed move rolls back, shows its mark at the foot and no banner", async () => {
    await start();
    server.fail = "all";
    await move("Move A down");
    expect(names()).toBe("A,B,C");
    expect(shownMarks()).toEqual(["The order did not save. Try again.Try again"]);
    expect(alerts()).toEqual([]);
    expect(scrolls).toEqual(["list"]);
    expect(h.stack.size()).toBe(0);
  });

  it("after a failed re-read, the screen holds the write, and the next Undo puts it back", async () => {
    await start();
    await move("Move A down");
    server.fail = "reads";
    await move("Move B down");
    expect(names()).toBe("A,B,C");
    server.fail = null;
    await press("Undo");
    expect(server.writes.at(-1)).toBe(ORDER("bac"));
  });

  it("after a failed re-read of an Undo, the screen shows the undone order", async () => {
    await start();
    await move("Move A down");
    // The Undo reads the layout first. Only a read after its write fails.
    server.readsFailAfter = server.writes.length + 1;
    await h.stack.ctrlZ();
    await settle();
    expect(server.writes.at(-1)).toBe(ORDER("abc"));
    expect(names()).toBe("A,B,C");
  });

  it("controls are off while the write runs, and a second move sends nothing", async () => {
    await start();
    const release = gate();
    labelled("Move A down").onClick();
    draw();
    expect(names()).toBe("B,A,C");
    expect(labelled("Move A up").disabled).toBe(true);
    expect(labelled("Restore OLD").disabled).toBe(true);
    expect(tag("fieldset")[0].disabled).toBe(true);
    labelled("Move A up").onClick();
    labelled("Restore OLD").onClick();
    tag("x-tabs")[0].onTabChange("deals");
    release();
    await settle();
    expect(server.writes).toHaveLength(1);
    expect(tag("x-tabs")[0].activeTab).toBe("leads");
  });

  it("controls are off while Ctrl+Z writes", async () => {
    await start();
    await move("Move A down");
    const release = gate();
    void h.stack.ctrlZ();
    await settle();
    expect(labelled("Move A down").disabled).toBe(true);
    release();
    await settle();
  });

  it("controls stay off while a mark still holds 'Saving…'", async () => {
    await start();
    await intoTheHold(() => labelled("Move A down").onClick());
    expect(labelled("Move A down").disabled).toBe(true);
    await new Promise((r) => setTimeout(r, 450));
  });

  it("a drop or an arrow while a Restore writes sends nothing", async () => {
    await start();
    const release = gate();
    labelled("Restore OLD").onClick();
    draw();
    labelled("Move A down").onClick();
    release();
    await settle();
    expect(server.writes).toEqual(["POST fields/leads/old/restore"]);
  });

  it("reads the layout again after a write", async () => {
    await start();
    server.fields.push(field("z", 9));
    await move("Move A down");
    expect(names()).toContain("Z");
  });

  it("an Undo of an order reads the layout first, so a field that came since stays", async () => {
    await start();
    await move("Move A down");
    server.fields.push(field("z", 9));
    await h.stack.ctrlZ();
    await settle();
    expect(server.writes.at(-1)).toContain('"z"');
  });

  it("a write of the order, or a Restore, that lands in another section records no Undo", async () => {
    await start();
    await landElsewhere(() => labelled("Move A down").onClick());
    server.writes = [];
    claimCrmScope(crmUndoScope("settings", "fields"));
    await new Promise((r) => setTimeout(r, 450));
    draw();
    await landElsewhere(() => labelled("Restore OLD").onClick());
  });

  it("a retire shows its result in the mark, with no Undo", async () => {
    await start();
    // The field dialog asks for the retire. It is a stand-in here, so ask it directly.
    const dialog = tag("x-field-dialog")[0];
    dialog.onRetire({ key: "a", label: "A" });
    draw();
    server.fail = "write";
    tag("x-confirm")[0].onConfirm();
    await settle();
    expect(shownMarks()).toEqual(["That was not removed. Try again.Try again"]);
    server.fail = null;
    await press("Try again");
    expect(labelled("Restore A")).toBeDefined();
    expect(shownMarks()).toEqual(["Saved ✓"]);
  });

  it("Restore saves with a mark, and Undo retires the field again", async () => {
    await start();
    await move("Restore OLD");
    expect(server.writes).toEqual(["POST fields/leads/old/restore"]);
    expect(names()).toBe("A,B,OLD,C");
    expect(shownMarks()).toEqual(["Saved ✓Undo"]);
    await press("Undo");
    expect(server.writes.at(-1)).toBe("DELETE fields/leads/old");
    expect(labelled("Restore OLD")).toBeDefined();
  });

  it("after a failed re-read, Restore and its Undo still show the stored state", async () => {
    await start();
    server.fail = "reads";
    await move("Restore OLD");
    expect(names()).toBe("A,B,OLD,C");
    await press("Undo");
    expect(labelled("Restore OLD")).toBeDefined();
    expect(names()).toBe("A,B,C");
  });

  it("a failed Restore keeps the field retired, with the reason", async () => {
    await start();
    server.fail = "all";
    await move("Restore OLD");
    expect(labelled("Restore OLD")).toBeDefined();
    expect(shownMarks()).toEqual(["The field did not come back. Try again.Try again"]);
    expect(alerts()).toEqual([]);
  });

  it("a failed section delete shows in the mark, not in a banner", async () => {
    await start();
    labelled("Delete Extra").onClick();
    draw();
    server.fail = "write";
    tag("x-confirm")[0].onConfirm();
    await settle();
    expect(shownMarks()).toEqual(["That was not removed. Try again.Try again"]);
    expect(alerts()).toEqual([]);
  });

  it("another tab shows no mark of this one, and its Ctrl+Z changes nothing", async () => {
    await start();
    await move("Move A down");
    tag("x-tabs")[0].onTabChange("deals");
    await settle();
    expect(shownMarks()).toEqual([]);
    expect(h.stack.size()).toBe(0);
  });

  it("a click on the tab on screen keeps the Undo", async () => {
    await start();
    await move("Move A down");
    tag("x-tabs")[0].onTabChange("leads");
    expect(h.stack.size()).toBe(1);
  });

  it("the marks are idle lines at the foot, with no room", async () => {
    await start();
    expect(lines().map((l) => [l.props["data-mark-line"], l.props.className])).toEqual(
      Array(3).fill(["list", "h-0 overflow-hidden"]),
    );
    const section = all((n) => n.props["aria-label"] === "Fields")[0];
    const kids = section.kids as Node[];
    expect(kids.slice(-3).map((k) => k.props["data-mark-line"])).toEqual(["list", "list", "list"]);
  });

  it("an Undo of an order keeps a new field, and drops a removed section", () => {
    const body = (keys: string, sections: string[], of: Record<string, string> = {}) => ({
      sections,
      fields: keys.split("").map((key) => ({ key, section_id: of[key] ?? null })),
    });
    expect(restoreLayout(body("abc", ["x"], { c: "x" }), body("cbad", []))).toEqual(body("adbc", []));
    expect(restoreLayout(body("ab", ["x"], { b: "x" }), body("ba", ["x"]))).toEqual(body("ab", ["x"], { b: "x" }));
  });

  it("a restored field takes its stored place", () => {
    const shown = {
      groups: [{ section: null, fields: [field("a", 0), field("b", 4)] }],
      retired: [field("old", 2, { retired: true })],
    } as any;
    expect(restoredLayout(shown, "old").groups[0].fields.map((f) => f.key)).toEqual(["a", "old", "b"]);
  });
});

describe("no mark lies over content", () => {
  it("holds in the source of the shared line", () => {
    const source = readFileSync(new URL("./MarkLine.tsx", import.meta.url), "utf-8");
    expect(source).not.toMatch(/(?<![\w-])(absolute|fixed|sticky)(?![\w-])/);
  });
});
