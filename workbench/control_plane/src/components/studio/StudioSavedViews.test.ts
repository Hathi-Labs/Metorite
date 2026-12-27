/**
 * STU-AF-10b-2 verify round 1 fence: the Studio strip over `ViewChips`.
 *
 * - F1: a view whose usable spec is blank, or that the server cut, never becomes the chip in effect
 *   by equality. "All" stays in effect on the default screen.
 * - F2: a view with a part that this list cannot show says so, and Update refuses to drop the part.
 * - F3: only the owner gets the share item, a share asks first, and only a viewer reads the
 *   dropped note under the strip.
 * - F4: the strip key changes with the page and the tab, so a pick does not carry over.
 * - F5: a chat write of a view reads the list again (`useLiveRefresh` on `studio`).
 * - F7: a failed list says so and hides Save. A save that answers 404 names the app, not a view.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { shareAction } from "@/components/ViewChips";
import type { BarField } from "@/lib/studio/filterBarModel";
import type { PageState } from "@/lib/studio/pageState";
import {
  SHARE_NOTE, autoViewId, defaultListState, unshownNote, stateToSpec, unshownParts, updateRefusal, withSavedView, type StudioSavedView,
} from "@/lib/studio/savedViewRows";
import {
  SAVE_UNREACHABLE, createStudioView, listFailed, listStudioViewsOrFailed,
} from "@/lib/studio/savedViewsDoor";

import { LIST_FAILED_SENTENCE, StudioSavedViewsStrip, studioStripKey } from "./StudioSavedViews";

const F = (key: string, type: string, extra: Partial<BarField> = {}): BarField => ({ key, type, hot: true, ...extra });
const FIELDS: BarField[] = [F("title", "text"), F("status", "select", { options: ["open", "done"] }), F("cost", "number")];
const S = (s: Partial<PageState>): PageState => ({ selected: null, filters: {}, tab: null, ...s });
const OPEN = { filter: [{ field: "status", op: "eq", value: "open" }] };
const V = (over: Partial<StudioSavedView>): StudioSavedView =>
  ({ id: "v", name: "View", shared: false, mine: true, position: 0, object: "orders", spec: {}, dropped: 0, ...over });

function draw(over: Record<string, unknown> = {}) {
  return renderToStaticMarkup(createElement(StudioSavedViewsStrip, {
    pkg: "11111111-1111-4111-8111-111111111111", object: "orders", fields: FIELDS, allLabel: "All orders",
    state: S({}), owner: false, update: () => undefined, views: [], failed: false,
    ...over,
  } as never));
}

describe("F1: the chip in effect by equality", () => {
  const blankShared = V({ id: "cut", name: "Cut", shared: true, mine: false, spec: {}, dropped: 1 });
  it("keeps All in effect on the default screen, even beside a blank view", () => {
    expect(autoViewId(S({}), [V({ id: "blank", spec: { filter: [] } }), blankShared], FIELDS)).toBeNull();
    const html = draw({ views: [blankShared] });
    expect(html).not.toContain("do not apply to you");
    expect(html).not.toContain("View options");
  });
  it("never matches a view that the server cut or that holds a part this list cannot show", () => {
    const st = S({ filters: { status: "open" } });
    expect(autoViewId(st, [V({ id: "ok", spec: OPEN })], FIELDS)).toBe("ok");
    expect(autoViewId(st, [V({ id: "cut", spec: OPEN, dropped: 1 })], FIELDS)).toBeNull();
    expect(autoViewId(st, [V({ id: "neq", spec: { filter: [...OPEN.filter, { field: "status", op: "neq", value: "done" }] } })], FIELDS)).toBeNull();
    expect(autoViewId(st, [V({ id: "cols", spec: { ...OPEN, columns: ["title"] } })], FIELDS)).toBeNull();
  });
});

describe("F2: a part that this list cannot show", () => {
  const neq = { filter: [{ field: "status", op: "neq", value: "done" }] };
  it("counts the dropped conditions and the columns, and says so", () => {
    expect(unshownParts(neq, FIELDS)).toBe(1);
    expect(unshownParts({ columns: ["title"] }, FIELDS)).toBe(1);
    expect(unshownParts(OPEN, FIELDS)).toBe(0);
    expect(unshownNote(1)).toBe("1 part of this view does not show in this list");
    expect(unshownNote(0)).toBeNull();
    const html = draw({ owner: true, views: [V({ id: "n", spec: neq })], initialPick: "n" });
    expect(html).toContain("1 part of this view does not show in this list");
  });
  it("refuses an Update that would drop a stored part, or store a blank view", () => {
    const changed = S({ filters: { status: "done" } });
    expect(updateRefusal(V({ spec: neq }), changed, FIELDS)).toMatch(/cannot show/);
    expect(updateRefusal(V({ spec: { ...OPEN, columns: ["title"] } }), changed, FIELDS)).toMatch(/cannot show/);
    expect(updateRefusal(V({ spec: OPEN, dropped: 2 }), changed, FIELDS)).toMatch(/cannot show/);
    expect(updateRefusal(V({ spec: OPEN }), S({}), FIELDS)).toMatch(/Set a filter/);
    expect(updateRefusal(V({ spec: OPEN }), changed, FIELDS)).toBeNull();
  });
  it("checks the refusal before the PATCH", () => {
    const src = readFileSync(resolve(__dirname, "StudioSavedViews.tsx"), "utf-8");
    const at = src.indexOf("onUpdate=");
    const body = src.slice(at, src.indexOf("onReset=", at));
    expect(body.indexOf("updateRefusal(")).toBeGreaterThan(-1);
    expect(body.indexOf("updateRefusal(")).toBeLessThan(body.indexOf("patchStudioView("));
  });
});

describe("F3: who shares, and the dropped note", () => {
  it("gives the share item to an admin only, and a share asks first", () => {
    expect(shareAction({ shared: false }, false, SHARE_NOTE)).toBe("none");
    expect(shareAction({ shared: true }, false, SHARE_NOTE)).toBe("none");
    expect(shareAction({ shared: false }, true, SHARE_NOTE)).toBe("ask");
    expect(shareAction({ shared: true }, true, SHARE_NOTE)).toBe("now");
    expect(shareAction({ shared: false }, true)).toBe("now");    const chips = readFileSync(resolve(__dirname, "../ViewChips.tsx"), "utf-8");
    expect(chips).toContain('onSelect: () => (share === "ask" ? setSharing(view) : void onShare(view))');
  });
  it("wires the owner flag: a viewer gets no options on a shared view of the owner", () => {
    const team = V({ id: "t", name: "Team", shared: true, mine: false, spec: OPEN });
    const st = S({ filters: { status: "open" } });
    expect(draw({ views: [team], state: st, owner: false })).not.toContain("View options for Team");
    expect(draw({ views: [team], state: st, owner: true })).toContain("View options for Team");
  });
  it("shows the dropped note under the strip to a viewer, and other words to the owner", () => {
    const cut = V({ id: "c", name: "Cut", shared: true, mine: false, spec: OPEN, dropped: 2 });
    expect(draw({ views: [cut], initialPick: "c" })).toContain("2 conditions do not apply to you");
    expect(draw({ views: [cut], initialPick: "c", owner: true })).toContain("2 filters of this view do not work now, because their fields are sensitive or gone");
    expect(draw({ views: [V({ id: "c", spec: OPEN })], initialPick: "c", owner: true })).not.toContain("do not work now");
  });
});

describe("SHARE-2c-2: a filter on a sensitive field is in no saved view", () => {
  const with_ = (level: string | undefined) => FIELDS.map((f) => (f.key === "cost" ? { ...f, label: "Cost", sensitivity: level } : f));
  const st = S({ filters: { status: "open", cost: "5.." } });
  it.each(["personal", "restricted"])("leaves a %s value out of each write, and says so before a save", (level) => {
    expect(stateToSpec(st, with_(level))).toEqual({ filter: OPEN.filter });
    expect(draw({ state: st, fields: with_(level) })).toContain("A saved view does not keep the filter on Cost, because that field is sensitive.");
    // The one sensitive filter makes no view, so the strip offers no save, and it still says why.
    const only = draw({ state: S({ filters: { cost: "5.." } }), fields: with_(level) });
    expect(only).not.toContain("Save view");
    expect(only).toContain("does not keep the filter on Cost");
    expect(draw({ state: S({ filters: { status: "open" } }), fields: with_(level) })).not.toContain("does not keep");
  });
  it("keeps the value of a field with no level, as before", () => {
    for (const level of [undefined, "normal"]) {
      expect(stateToSpec(st, with_(level))).toEqual({ filter: [...OPEN.filter, { field: "cost", op: "gte", value: 5 }] });
      expect(draw({ state: st, fields: with_(level) })).not.toContain("does not keep");
    }
  });
});

describe("F4: a pick does not outlive its page or tab", () => {
  it("keys the strip by the package, the object, the page and the tab", () => {
    const k = studioStripKey("p", "orders", "home", null);
    expect(studioStripKey("p", "orders", "other", null)).not.toBe(k);
    expect(studioStripKey("p", "orders", "home", "t2")).not.toBe(k);
    expect(studioStripKey("p", "orders", "home", undefined)).toBe(k);
    const frame = readFileSync(resolve(__dirname, "../../app/studio/package-preview/AppFrame.tsx"), "utf-8");
    expect(frame).toContain("key={studioStripKey(pkg, target.object, built.page.id, state.tab)}");
  });
});

describe("F5: a chat write reads the list again", () => {
  it("calls useLiveRefresh on the studio event", () => {
    const src = readFileSync(resolve(__dirname, "StudioSavedViews.tsx"), "utf-8");
    expect(src).toMatch(/useLiveRefresh\(\(\) => invalidateViews\(STUDIO_VIEWS_PREFIX\), "studio"\)/);
  });
});

describe("F7: a failed list and a save that answers 404", () => {
  const fake = (status: number, body: unknown) =>
    vi.fn(async () => ({ status, json: async () => body }) as unknown as Response) as unknown as typeof fetch;
  it("marks a failed list, says so and hides Save", async () => {
    const got = await listStudioViewsOrFailed("p", "orders", fake(502, {}));
    expect(got).toHaveLength(0);
    expect(listFailed(got)).toBe(true);
    expect(listFailed(await listStudioViewsOrFailed("p", "orders", fake(200, { views: [] })))).toBe(false);
    const st = S({ filters: { status: "open" } });
    const failed = draw({ state: st, failed: true });
    expect(failed).toContain(LIST_FAILED_SENTENCE);
    expect(failed).not.toContain("Save view");
    expect(draw({ state: st })).toContain("Save view");
  });
  it("names the app on a 404 of a save", async () => {
    await expect(createStudioView("p", { object: "orders", name: "N", shared: false, spec: {} }, fake(404, {})))
      .rejects.toMatchObject({ message: SAVE_UNREACHABLE });
  });
});

/**
 * STU-LY-7c: a list that a dashboard tile opened holds the tile filter, which no chip shows.
 * Mutation: pass `allActive` as true. "All is not active" turns red.
 * Mutation: leave the tile keys in `defaultListState`. "a click on All clears the tile" turns red.
 */
describe("STU-LY-7c: a list that a tile opened", () => {
  const TILE = { tile: "open", tpage: "home", tperiod: "7d" as const };
  const pressed = (html: string, label: string) => new RegExp(`aria-pressed="true"[^>]*>(?:(?!</button>).)*${label}`).test(html);
  it("All is not active, and a view that matches the bar is not active either", () => {
    expect(pressed(draw(), "All orders")).toBe(true);
    expect(pressed(draw({ state: S(TILE) }), "All orders")).toBe(false);
    const views = [V({ id: "ok", name: "Open ones", spec: OPEN })];
    expect(pressed(draw({ views, state: S({ filters: { status: "open" } }) }), "Open ones")).toBe(true);
    expect(pressed(draw({ views, state: S({ ...TILE, filters: { status: "open" } }) }), "Open ones")).toBe(false);
  });
  it("a click on All clears the tile, and so does a pick of a saved view", () => {
    const all = defaultListState(S({ ...TILE, page: "list", q: "x", hide: "cost" }));
    expect(all).toEqual(S({ page: "list", hide: "cost" }));
    const picked = withSavedView(S({ ...TILE, page: "list" }), OPEN, FIELDS);
    expect(picked.tile).toBeUndefined();
    expect(picked.tpage).toBeUndefined();
    expect(picked.tperiod).toBeUndefined();
    expect(picked.filters).toEqual({ status: "open" });
  });
});
