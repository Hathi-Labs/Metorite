/**
 * BRAIN-8b-2 fence: the table of CRM records or project tasks. The vitest env has no DOM, so the table draws from the cache,
 * and the test calls the `onClick` that the table gives each button.
 *
 * Mutation: send no `page_size` -> "asks for a page of 25" turns red.
 * Mutation: draw the empty state in a preview -> "a preview says that it has none" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const buttons = vi.hoisted(() => [] as { children?: unknown; disabled?: boolean; onClick?: () => void }[]);
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/studio/package-preview" }));
vi.mock("@/components/ui/Button", async () => {
  const react = await import("react");
  return { default: (p: (typeof buttons)[number]) => { buttons.push(p); return react.createElement("button", { disabled: p.disabled }, p.children as string); } };
});

/** A failed read. The server render runs no effect, so the real hook never reports one here. */
const fault = vi.hoisted(() => ({ error: null as string | null }));
vi.mock("@/lib/useCachedResource", async (orig) => {
  const real = await orig<typeof import("@/lib/useCachedResource")>();
  return { ...real, useCachedResource: (...args: Parameters<typeof real.useCachedResource>) => {
    const got = real.useCachedResource(...args);
    return fault.error ? { ...got, data: undefined, loading: false, error: fault.error } : got;
  } };
});

import StudioCoreTable, { CORE_PREVIEW_SENTENCE, CORE_TOO_BIG_SENTENCE, CoreTablePage } from "@/components/studio/StudioCoreTable";
import { clearAll, put } from "@/lib/dataCache";
import { CORE_COLUMNS, CORE_TABLE_PAGE } from "@/lib/studio/coreColumns";
import { sourceKey, withMeta, type Row, type StudioDataDoor } from "@/lib/studio/dataDoor";
import { CORE_BIG_SENTENCE, CORE_DENIED_SENTENCE } from "@/lib/studio/realDoor";
import { makeSampleDoor } from "@/lib/studio/sampleDoor";
import { makeDraftDoor, makeRefusingDoor, makeTestDoor } from "@/lib/studio/sampleRows";
import type { ViewCoreTable } from "@/lib/studio/viewBlocks";

beforeEach(() => { fault.error = null; clearAll(); buttons.length = 0; });

const ACTION = "crm.list_deals";
const pick = (...keys: string[]) => keys.map((k) => CORE_COLUMNS[ACTION].find((c) => c[0] === k)!);
const MODEL: ViewCoreTable = { kind: "core", title: "Open deals", action: ACTION, columns: pick("name", "amount", "owner_email") };
const door: StudioDataDoor = { scope: "p1:live", read: async () => [], run: async () => ({ ok: true }) };
const row = (n: number): Row => ({ id: `secret-id-${n}`, name: `Deal ${n}`, amount: 1000 * n, currency: "INR", owner_email: "asha@example.com",
  company_id: "raw-company", custom: { gst_no: "PRIVATE" } });
const seed = (page: number, rows: Row[], total?: number, d = door) =>
  put(sourceKey(d, { action: ACTION, args: { page, page_size: CORE_TABLE_PAGE } }), withMeta(rows, total === undefined ? {} : { total }));
const draw = (page = 1, onPage = vi.fn()) => renderToStaticMarkup(createElement(CoreTablePage, { model: MODEL, door, page, onPage }));
const button = (label: string) => buttons.find((b) => b.children === label);

describe("StudioCoreTable", () => {
  it("shows the named columns only, with no link, no edit, no search box and no id", () => {
    seed(1, [row(1), row(2)], 2);
    const html = renderToStaticMarkup(createElement(StudioCoreTable, { model: MODEL, door }));
    for (const words of ["Open deals", ">Deal<", ">Amount<", ">Owner<", "Deal 1", "₹2,000.00", "Rows 1 to 2 of 2"]) expect(html).toContain(words);
    expect(html).not.toMatch(/PRIVATE|raw-company|secret-id|<a |<input|data-cell-edit|data-row-select|cursor:pointer/);
    expect(button("Next")).toBeUndefined();
  });
  it("asks for a page of 25, and Previous and Next move one page", () => {
    const rows = Array.from({ length: 25 }, (_, i) => row(i + 1));
    seed(1, rows, 61); seed(2, rows, 61); seed(3, rows.slice(0, 11), 61);
    const go = vi.fn();
    expect(draw(1, go)).toContain("Rows 1 to 25 of 61");
    expect([button("Previous")?.disabled, button("Next")?.disabled]).toEqual([true, false]);
    buttons.length = 0;
    expect(draw(2, go)).toContain("Rows 26 to 50 of 61");
    button("Previous")?.onClick?.(); button("Next")?.onClick?.();
    expect(go.mock.calls).toEqual([[1], [3]]);
    buttons.length = 0;
    expect(draw(3, go)).toContain("Rows 51 to 61 of 61");
    expect([button("Previous")?.disabled, button("Next")?.disabled]).toEqual([false, true]);
  });
  it("a page past the end keeps the way back, and an empty list says so", () => {
    seed(4, [], 61);
    expect(draw(4)).toContain("This page has no rows.");
    expect(button("Previous")?.disabled).toBe(false);
    seed(1, [], 0);
    expect(draw(1)).toContain("There are no CRM deals that you can see.");
  });
  it("a page over the size limit says so and keeps Next, and a refusal shows the sentence of the door with no Next", () => {
    fault.error = CORE_BIG_SENTENCE;
    expect(draw(1)).toContain(CORE_TOO_BIG_SENTENCE);
    expect(button("Next")?.disabled).toBe(false);
    buttons.length = 0;
    fault.error = CORE_DENIED_SENTENCE;
    expect(draw(1)).toContain(CORE_DENIED_SENTENCE);
    expect(buttons).toHaveLength(0);
  });
  it("a preview says that it has none, and every sample door gives no row", async () => {
    const fields = { visit: [{ key: "title", type: "text" as const }] };
    for (const d of [makeSampleDoor(undefined, undefined, 0), makeDraftDoor("p", fields), makeRefusingDoor("p", fields), makeTestDoor("p", fields)]) {
      expect(await d.read({ action: ACTION, args: { page: 1 } }), d.scope).toEqual([]);
      const html = renderToStaticMarkup(createElement(StudioCoreTable, { model: MODEL, door: d }));
      expect(html, d.scope).toContain(CORE_PREVIEW_SENTENCE);
      expect(html).not.toMatch(/There are no|Loading|aria-busy/);
    }
  });
});
