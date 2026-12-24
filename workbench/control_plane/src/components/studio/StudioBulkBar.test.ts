/**
 * STU-LY-2b fence: the bulk bar as a Studio Table draws it (task 3356).
 *
 * This package has no DOM runner. So `Button` and `ConfirmDialog` are stubs that keep their
 * props, and a test presses a control through them. The effects of the Table run during the
 * render when a test asks, so the prune of a new read has a fence too. The run itself is
 * fenced in `lib/studio/bulkAction.test.ts`.
 *
 * Mutation 1: drop `select={select}` from `StudioTable`. "draws a tick on each row" turns red.
 * Mutation 2: draw the bar at zero selection. "no bar before the first tick" turns red.
 * Mutation 3: let a bulk button call `confirm`. "a button opens the question" turns red.
 * Mutation 4: drop the `bulk.keep` effect of `StudioTable`. "a new read drops" turns red.
 * Mutation 5: drop `gridProps.bulk` from `needsDoor`. "a table with bulk only" turns red.
 * Mutation 6: put the tick inside the title link. "a tick is outside" turns red.
 * Mutation 7: give `bar` all rows in place of `kept`. "the filter box" turns red.
 * Mutation 8: drop the `watched` branch of the confirm handler. "a member who left" turns red.
 * Mutation 9: take `bulkScope` out of the memo of the store. "each page and view" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const toasts = vi.hoisted(() => ({ show: vi.fn() }));
vi.mock("@/components/ui/Toast", () => ({ useToast: () => toasts }));

const seen = vi.hoisted(() => ({
  buttons: [] as Array<Record<string, unknown>>,
  dialog: null as Record<string, unknown> | null,
  runEffects: false,
}));

vi.mock("react", async (original) => {
  const actual = await original<typeof import("react")>();
  return {
    ...actual,
    useEffect: (fn: () => void, deps?: unknown[]) => {
      if (seen.runEffects) { fn(); return; }
      actual.useEffect(fn, deps);
    },
  };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/studio/package-preview",
}));
vi.mock("@/components/ui/Button", async () => {
  const { createElement: h } = await vi.importActual<typeof import("react")>("react");
  const Button = (props: Record<string, unknown>) => {
    seen.buttons.push(props);
    return h("button", {
      "data-bulk-action": props["data-bulk-action"] as string | undefined,
      "aria-label": props["aria-label"] as string | undefined,
      disabled: props.disabled === true,
    }, props.children as ReactNode);
  };
  return { default: Button, Button };
});
vi.mock("@/components/ui/ConfirmDialog", () => ({
  default: (props: Record<string, unknown>) => { seen.dialog = props; return null; },
}));

import GenerativeUINode from "@/components/GenerativeUINode";
import { DataGrid, GridCurrentRow, type GridSelect } from "@/components/genUITemplates";
import StudioBulkBar, { BulkBarRow, BulkReport, hiddenCount } from "@/components/studio/StudioBulkBar";
import StudioTable from "@/components/studio/StudioTable";
import { clearAll, put } from "@/lib/dataCache";
import { tableBlock } from "@/lib/studio/blocks";
import { type BulkAction, createBulkStore } from "@/lib/studio/bulkAction";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { type ActionResult, type StudioDataDoor, sourceKey } from "@/lib/studio/dataDoor";
import type { FieldSpec } from "@/lib/studio/fieldCheck";

beforeEach(() => {
  clearAll();
  seen.buttons.length = 0;
  seen.dialog = null;
  seen.runEffects = false;
  toasts.show.mockClear();
});

type Run = (action: string, args?: Record<string, unknown>) => Promise<ActionResult>;
function fakeDoor(run: Run = async () => ({ ok: true })): StudioDataDoor & { run: ReturnType<typeof vi.fn> } {
  return { scope: "t:bar", read: async () => [], run: vi.fn(run) };
}

const FIELDS: FieldSpec[] = [{ key: "name", type: "text", label: "Name" }, { key: "qty", type: "number", label: "Qty" }];
const ROWS = [{ id: "a", name: "Acme", qty: 1 }, { id: "b", name: "Bolt", qty: 2 }, { id: "c", name: "Core", qty: 3 }];
const SOURCE = { action: "object:visit.list" };
const ACTIONS: BulkAction[] = [
  { action: "mark_done", label: "Mark done", remove: false },
  { action: "remove_visit", label: "Remove visit", remove: true },
];
const DATA = { title: "Visits", fields: FIELDS, filterable: true, openBase: "/x?record=", bulk: ACTIONS };

const drawTable = (door: StudioDataDoor, store = createBulkStore(door), data: Record<string, unknown> = DATA, rows = ROWS) =>
  renderToStaticMarkup(createElement(StudioTable, { data, rows, door, source: SOURCE, bulkStore: store }));

const press = (id: string) => {
  const button = seen.buttons.find((b) => b["data-bulk-action"] === id);
  (button?.onClick as () => void)();
};

describe("when there is no bulk bar", () => {
  it("a table with no bulk draws no tick and no bar", () => {
    const html = drawTable(fakeDoor(), undefined, { ...DATA, bulk: undefined, editable: true });
    expect(html).not.toContain('type="checkbox"');
    expect(html).not.toContain("data-bulk-slot");
    expect(html).not.toContain("data-row-select");
  });

  const bound = (bulk: BulkAction[] | undefined) => {
    const door = fakeDoor();
    put(sourceKey(door, SOURCE), ROWS);
    return renderToStaticMarkup(createElement(StudioDataContext.Provider, { value: door },
      createElement(GenerativeUINode, { spec: tableBlock(FIELDS, SOURCE, "Visits", { bulk }) })));
  };

  it("a table with bulk only, with no inline edit and no row action, draws the ticks", () => {
    expect(bound(ACTIONS)).toContain('aria-label="Select Acme"');
    expect(bound(undefined)).not.toContain('type="checkbox"');
    expect(bound([])).not.toContain('type="checkbox"');
  });
});

describe("the ticks and the bar", () => {
  it("draws a tick on each row, named by the row, and no bar before the first tick", () => {
    const html = drawTable(fakeDoor());
    for (const name of ["Acme", "Bolt", "Core"]) expect(html).toContain(`aria-label="Select ${name}"`);
    expect(html).toContain("data-bulk-slot");
    expect(html).not.toContain("data-bulk-bar");
    expect(html).not.toContain("selected");
  });

  it("the first tick shows the bar with the count and one button for each action", () => {
    const door = fakeDoor();
    const store = createBulkStore(door);
    store.toggle("b");
    const html = drawTable(door, store);
    expect(html).toContain("data-bulk-bar");
    expect(html).toContain("1 selected");
    expect(html).toContain('data-bulk-action="mark_done"');
    expect(html).toContain(">Mark done</button>");
    expect(html).toContain(">Remove visit</button>");
    expect(html).toContain("Clear selection");
    expect(html.match(/data-bulk-action=/g)).toHaveLength(2);
    expect(html.match(/checked=""/g)).toHaveLength(1);
    expect(door.run).not.toHaveBeenCalled();
  });

  it("a button opens the question with the action and the count, and Cancel sends nothing", () => {
    const door = fakeDoor();
    const store = createBulkStore(door);
    store.toggle("a");
    store.toggle("b");
    drawTable(door, store);
    expect(seen.dialog?.open).toBe(false);
    press("mark_done");
    drawTable(door, store);
    expect(seen.dialog).toMatchObject({ open: true, title: "Mark done?", confirmLabel: "Mark done", confirmVariant: "primary" });
    expect(String(seen.dialog?.body)).toContain("2 records");
    (seen.dialog?.onCancel as () => void)();
    expect(store.getState().asking).toBeNull();
    expect(door.run).not.toHaveBeenCalled();
  });

  it("a delete asks in the destructive words", () => {
    const door = fakeDoor();
    const store = createBulkStore(door);
    store.toggle("a");
    drawTable(door, store);
    press("remove_visit");
    drawTable(door, store);
    expect(seen.dialog).toMatchObject({ confirmVariant: "destructive", confirmLabel: "Delete 1 record" });
  });

  it("Confirm sends one run for each selected record, and a second press sends nothing", async () => {
    let release: (r: ActionResult) => void = () => {};
    const door = fakeDoor(() => new Promise((r) => { release = r; }));
    const store = createBulkStore(door);
    store.toggle("a");
    drawTable(door, store);
    press("mark_done");
    drawTable(door, store);
    (seen.dialog?.onConfirm as () => void)();
    (seen.dialog?.onConfirm as () => void)();
    seen.buttons.length = 0;
    const html = drawTable(door, store);
    expect(seen.dialog).toMatchObject({ open: true, busy: true });
    expect(html).toContain("disabled");
    expect(seen.buttons.filter((b) => b["data-bulk-action"]).every((b) => b.disabled === true)).toBe(true);
    release({ ok: true });
    await new Promise((r) => setTimeout(r, 0));
    expect(door.run.mock.calls).toEqual([["mark_done", { id: "a" }]]);
  });

  it("lists each failed row by name, and a failed row stays ticked", async () => {
    const door = fakeDoor(async (_a, args) => (args?.id === "b" ? { ok: false, message: "Visit is locked." }
      : args?.id === "c" ? { ok: false, message: "This change waits for an approval, so it is not saved yet." }
        : { ok: true }));
    const store = createBulkStore(door);
    ["a", "b", "c"].forEach((id) => store.toggle(id));
    drawTable(door, store);
    press("mark_done");
    await store.confirm();
    const html = drawTable(door, store);
    expect(html).toContain('role="alert"');
    expect(html).toContain("Mark done: 1 of 3 records done. 1 waiting for approval. 1 failed.");
    expect(html).toContain("Bolt</span>");
    expect(html).toContain(": Visit is locked.");
    expect(html).toContain('data-bulk-problem="failed"');
    expect(html).toContain('data-bulk-problem="waiting"');
    expect(html).toContain("1 selected");
    expect(html.match(/checked=""/g)).toHaveLength(1);
  });

  it("a result with only waiting rows is a status and not an alert", () => {
    const html = renderToStaticMarkup(createElement(BulkReport, {
      result: { label: "Mark done", total: 1, done: 0, problems: [{ id: "a", name: "Acme", waiting: true, message: "Waits." }] },
      onDismiss: () => {},
    }));
    expect(html).toContain('role="status"');
    expect(html).not.toContain('role="alert"');
  });
});

describe("a run that ends after the member left", () => {
  const failing = () => fakeDoor(async (_a, args) => (args?.id === "b" ? { ok: false, message: "Visit is locked." } : { ok: true }));
  const startRun = async (watch: boolean, door = failing()) => {
    const store = createBulkStore(door);
    ["a", "b"].forEach((id) => store.toggle(id));
    drawTable(door, store);
    press("mark_done");
    drawTable(door, store);
    // A static render subscribes to nothing, so a view that stays is a listener that the test adds.
    if (watch) store.subscribe(() => {});
    (seen.dialog?.onConfirm as () => void)();
    await new Promise((r) => setTimeout(r, 0));
  };

  it("a member who left the table gets a toast that names the failed rows", async () => {
    await startRun(false);
    expect(toasts.show.mock.calls).toEqual([[{
      variant: "error", title: "Mark done: 1 of 2 records done. 1 failed.", description: "Failed: Bolt.",
    }]]);
  });

  it("with the table still there, the list says it and no toast does", async () => {
    await startRun(true);
    expect(toasts.show).not.toHaveBeenCalled();
  });

  it("a run with no problem says so in one toast", async () => {
    await startRun(true, fakeDoor());
    expect(toasts.show.mock.calls).toEqual([[{ variant: "success", title: "Mark done: 2 of 2 records done." }]]);
  });

  it("each page and view has its own store in the Table", () => {
    // No DOM, so no test can switch a page of a mounted Table. This pins what makes the store new.
    const src = readFileSync(resolve(__dirname, "StudioTable.tsx"), "utf8");
    expect(src).toContain("bulkStore ?? bulkStoreFor(door, bulkScope), [bulkStore, door, bulkScope, bulkKey]");
  });
});

describe("a new read", () => {
  it("a new read drops the ticks of the ids that the rows no longer hold", () => {
    const door = fakeDoor();
    const store = createBulkStore(door);
    ["a", "b"].forEach((id) => store.toggle(id));
    seen.runEffects = true;
    drawTable(door, store, DATA, ROWS.slice(1));
    expect([...store.getState().selected]).toEqual(["b"]);
  });
});

describe("the filter box", () => {
  // The rule: the box hides rows and keeps their ticks. The bar and the question count them.
  it("the filter box keeps a hidden tick: the bar and the question say so, and the action still runs on it", async () => {
    const door = fakeDoor();
    const store = createBulkStore(door);
    ["a", "b"].forEach((id) => store.toggle(id));
    const rows = ROWS.map((r) => ({ id: r.id, name: r.name }));
    const shown = new Set(["a"]);
    expect(hiddenCount(store.getState().selected, shown)).toBe(1);
    const draw = () => renderToStaticMarkup(createElement(StudioBulkBar, { store, actions: ACTIONS, rows, shown }));
    expect(draw()).toContain("2 selected, 1 hidden by the filter box");
    press("mark_done");
    draw();
    expect(seen.dialog?.note).toBe("The filter box hides 1 record of this selection. The action runs on it too.");
    await store.confirm();
    expect(door.run.mock.calls.map((c) => c[1])).toEqual([{ id: "a" }, { id: "b" }]);
  });

  it("the grid gives the bar the ids of the rows that the filter box keeps", () => {
    const got: string[][] = [];
    const select: GridSelect = {
      selected: () => false, toggle: () => {}, label: (id) => id,
      bar: (shown) => { got.push([...shown]); return null; },
    };
    renderToStaticMarkup(createElement(DataGrid, {
      data: { columns: ["Name"], rows: [{ id: "a", cells: ["Acme"] }, { cells: ["No id"] }], filterable: true, openBase: "" }, select,
    }));
    expect(got[0]).toEqual(["a"]);
    // No DOM, so no test can type in the box. This pins that the bar takes `kept`, the filtered rows.
    const src = readFileSync(resolve(__dirname, "../genui/DataGrid.tsx"), "utf8");
    expect(src).toContain("select.bar(new Set(kept.map((r) => str(r.id)).filter(Boolean)))");
  });

  it("the bar of no selection draws no group", () => {
    const html = renderToStaticMarkup(createElement(BulkBarRow, {
      state: { selected: new Set<string>(), running: false }, actions: ACTIONS, shown: new Set<string>(),
      onAsk: () => {}, onClear: () => {},
    }));
    expect(html).not.toContain("data-bulk-bar");
    expect(seen.buttons).toHaveLength(0);
  });
});

describe("a tick and the row", () => {
  const select: GridSelect = { selected: () => false, toggle: () => {}, label: (id) => `Select ${id}`, bar: () => null };
  // A title link needs a record id of the store's shape, a UUID.
  const ID = "123e4567-e89b-12d3-a456-426614174000";
  const data = { columns: ["Name", "Qty"], rows: [{ id: ID, cells: ["Acme", "1"] }], openBase: "/x?record=" };
  // The title (column 0) stays a link, and column 1 edits.
  const edit = { can: (i: number) => i === 1, editor: () => null, open: () => {}, pending: () => false };

  for (const layout of ["table", "stacked"] as const) {
    it(`a tick is outside the title link and the cell edit button, in the ${layout} layout`, () => {
      const html = renderToStaticMarkup(createElement(DataGrid, { data, layout, select, edit }));
      const label = /<label data-row-select=""[^>]*>(.*?)<\/label>/.exec(html);
      expect(label?.[1]).toContain('type="checkbox"');
      expect(label?.[1]).not.toContain("<a ");
      // Each link and each edit button closes before the tick opens, or opens after it closes.
      for (const m of html.matchAll(/<(a|button)[\s>][\s\S]*?<\/\1>/g)) expect(m[0]).not.toContain("data-row-select");
      expect(html).toContain(`href="/x?record=${ID}"`);
      expect(html).toContain('aria-label="Edit Qty"');
    });

    // STU-LY-6c marks the open row, and STU-LY-2b adds the tick. One grid may hold both.
    it(`the mark of the open row stays beside the tick, in the ${layout} layout`, () => {
      const html = renderToStaticMarkup(createElement(GridCurrentRow.Provider, { value: ID },
        createElement(DataGrid, { data, layout, select })));
      expect(html).toContain('aria-current="true"');
      expect(html).toContain("data-row-select");
    });

    it(`a grid with no select draws no tick, in the ${layout} layout`, () => {
      const html = renderToStaticMarkup(createElement(DataGrid, { data, layout }));
      expect(html).not.toContain("data-row-select");
      expect(html).not.toContain('type="checkbox"');
    });
  }
});
