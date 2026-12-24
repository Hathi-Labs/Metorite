/**
 * STU-AF-10b-2 fence: the door of the saved views, and the strip rules over it. The four requests
 * send the verb and the path of AF-10a. A refusal gives the server's sentence. A 404 never says why.
 * The strip opens a view into the page state and keeps every other key, and only a viewer sees the
 * dropped note. The markup case draws `ViewChips` with the Studio share note.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import ViewChips from "@/components/ViewChips";

import type { BarField } from "./filterBarModel";
import type { PageState } from "./pageState";
import {
  SHARE_NOTE, defaultListState, droppedNote, isBlankSpec, listDirty, stateToSpec, studioDeleteCopy, withSavedView,
} from "./savedViewRows";
import {
  STUDIO_VIEWS_PREFIX, ViewDoorError, createStudioView, deleteStudioView, listStudioViews, patchStudioView,
  refusalOfView, studioViewScope,
} from "./savedViewsDoor";

const PKG = "11111111-1111-4111-8111-111111111111";
const VID = "22222222-2222-4222-8222-222222222222";

function fake(status: number, body: unknown) {
  return vi.fn(async (..._a: Parameters<typeof fetch>) =>
    ({ status, json: async () => body }) as unknown as Response);
}

const WIRE = {
  id: VID, object: "orders", name: "Open", shared: true, mine: false,
  spec: { filter: [{ field: "status", op: "eq", value: "open" }] }, position: 0, dropped: 2,
};

describe("the views door", () => {
  it("keys the cache under its own prefix", () => {
    expect(STUDIO_VIEWS_PREFIX).toBe("studio-views:");
    expect(studioViewScope(PKG, "orders")).toBe(`${PKG}:orders`);
  });

  it("lists the views of one object with GET and maps each to a seam view", async () => {
    const f = fake(200, { views: [WIRE, { bad: true }, "x"] });
    const got = await listStudioViews(PKG, "orders", f as unknown as typeof fetch);
    expect(f.mock.calls[0][0]).toBe(`/api/studio/packages/${PKG}/views?object=orders`);
    expect(f.mock.calls[0][1]).toBeUndefined();
    expect(got).toHaveLength(1);
    expect(got[0]).toMatchObject({ id: VID, name: "Open", shared: true, mine: false, dropped: 2 });
  });

  it("saves with POST, changes with PATCH and deletes with DELETE", async () => {
    const made = fake(201, { view: { ...WIRE, mine: true, shared: false } });
    const spec = { filter: [] };
    const view = await createStudioView(PKG, { object: "orders", name: "Mine", shared: false, spec },
      made as unknown as typeof fetch);
    expect(made.mock.calls[0][0]).toBe(`/api/studio/packages/${PKG}/views`);
    expect(made.mock.calls[0][1]).toMatchObject({ method: "POST" });
    expect(JSON.parse(String(made.mock.calls[0][1]?.body))).toEqual({ object: "orders", name: "Mine", shared: false, spec });
    expect(view.mine).toBe(true);

    const patched = fake(200, { view: WIRE });
    await patchStudioView(PKG, VID, { shared: true }, patched as unknown as typeof fetch);
    expect(patched.mock.calls[0][0]).toBe(`/api/studio/packages/${PKG}/views/${VID}`);
    expect(patched.mock.calls[0][1]).toMatchObject({ method: "PATCH", body: '{"shared":true}' });

    const gone = fake(200, { deleted: true, id: VID });
    await deleteStudioView(PKG, VID, gone as unknown as typeof fetch);
    expect(gone.mock.calls[0][1]).toMatchObject({ method: "DELETE" });
  });

  it("throws the server's sentence on a refusal, and never a reason on 404", async () => {
    const ro = fake(403, { detail: { code: "read_only", message: "Only its owner shares a view." } });
    await expect(patchStudioView(PKG, VID, { shared: true }, ro as unknown as typeof fetch))
      .rejects.toMatchObject({ message: "Only its owner shares a view.", status: 403, code: "read_only" });
    const missing = refusalOfView(404, { detail: { message: "private view of x@y" } }, "fallback");
    expect(missing.message).toBe("That view is gone. Reload the page.");
    expect(refusalOfView(500, "nonsense", "The view was not saved. Try again.").message)
      .toBe("The view was not saved. Try again.");
    const failed = fake(502, {});
    await expect(listStudioViews(PKG, "orders", failed as unknown as typeof fetch)).rejects.toBeInstanceOf(ViewDoorError);
  });
});

const F = (key: string, type: string, extra: Partial<BarField> = {}): BarField => ({ key, type, hot: true, ...extra });
const FIELDS: BarField[] = [F("title", "text"), F("status", "select", { options: ["open", "done"] }), F("cost", "number")];
const S = (s: Partial<PageState>): PageState => ({ selected: null, filters: {}, tab: null, ...s });

describe("the strip rules", () => {
  it("opens a view into the page state and keeps the tab, the pick, the group and the columns", () => {
    const before = S({ tab: "t", selected: "r1", group: "status", hide: "cost", q: "old", filters: { cost: "1..2" } });
    const after = withSavedView(before, { filter: [{ field: "status", op: "eq", value: "open" }], sort: { field: "cost", dir: "desc" } }, FIELDS);
    expect(after).toEqual(S({ tab: "t", selected: "r1", group: "status", hide: "cost", filters: { status: "open" }, sort: "-cost" }));
    expect(defaultListState(after)).toEqual(S({ tab: "t", selected: "r1", group: "status", hide: "cost" }));
  });

  it("decides the save control by the seam's dirtyState", () => {
    expect(listDirty(S({}), null, FIELDS)).toBe("blank");
    expect(listDirty(S({ filters: { status: "open" } }), null, FIELDS)).toBe("unsaved");
    const view = { spec: { filter: [{ field: "status", op: "eq", value: "open" }] } };
    expect(listDirty(S({ filters: { status: "open" } }), view, FIELDS)).toBe("clean");
    expect(listDirty(S({ filters: { status: "done" } }), view, FIELDS)).toBe("changed");
    expect(isBlankSpec(stateToSpec(S({ layout: "board" }), FIELDS))).toBe(false);
  });

  it("shows the dropped note to a viewer, and other words to the owner", () => {
    expect(droppedNote(2, true)).toBe("2 conditions do not apply to you");
    expect(droppedNote(2, false)).toContain("do not work now");
  });

  it("says that a shared view goes for each member", () => {
    expect(studioDeleteCopy({ name: "Open", shared: true }).body).toContain("shared");
    expect(studioDeleteCopy({ name: "Mine", shared: false }).body).not.toContain("shared");
  });
});

describe("ViewChips with the Studio share note", () => {
  const draw = (over: Record<string, unknown> = {}) =>
    renderToStaticMarkup(createElement(ViewChips as never, {
      allLabel: "All orders",
      views: [
        { id: "a", name: "Mine", shared: false, mine: true, position: 0 },
        { id: "b", name: "Open", shared: true, mine: false, position: 0 },
      ],
      activeId: null, dirty: "blank", isAdmin: false,
      onSelect: () => undefined, onSave: async () => undefined, onUpdate: async () => undefined,
      onReset: () => undefined, onRename: async () => undefined, onShare: async () => undefined,
      onDelete: async () => undefined, deleteCopy: studioDeleteCopy, shareNote: SHARE_NOTE,
      ...over,
    }));

  it("draws the private view before the shared one, with the default chip first", () => {
    const html = draw();
    expect(html.indexOf("All orders")).toBeLessThan(html.indexOf("Mine"));
    expect(html.indexOf("Mine")).toBeLessThan(html.indexOf("Open"));
    expect(html).toContain("Open (shared)");
  });

  it("names every viewer in the share note", () => {
    expect(SHARE_NOTE).toMatch(/Every member/);
  });
});
