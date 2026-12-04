/**
 * LOOK-4b-2. The browser run of the layout report, with the measure injected. Node has no DOM,
 * so a small fake element stands in for the element that `fromDom` reads.
 *
 * Mutation 1: set `empty_states_probed` to true in runLayoutReport (pass [] and not null). "no empty probe" turns red.
 * Mutation 2: swap the two widths in runLayoutReport. "opens 390 then desktop" turns red.
 * Mutation 3: drop `page.dispose()` from the finally block. "disposes each page" turns red.
 * Mutation 4: drop the delete in frameUrl. "the frame URL has no probe key" turns red.
 */
import { describe, expect, it } from "vitest";
import { DESKTOP_WIDTH, MOBILE_WIDTH, frameUrl, probeRequested, runLayoutReport } from "./layoutProbe";
import type { LNode, Measure } from "./layoutReport";

function el(tag: string, text: string, children: unknown[] = [], attrs: Record<string, string> = {}): Element {
  const textNode = { nodeType: 3, textContent: text };
  const kids = children as { textContent: string }[];
  return {
    tagName: tag.toUpperCase(),
    attributes: Object.entries(attrs).map(([name, value]) => ({ name, value })),
    childNodes: [...(text ? [textNode] : []), ...kids],
    children: kids,
    textContent: text + kids.map((k) => k.textContent).join(""),
  } as unknown as Element;
}

const WIDE: Measure = {
  rect: (n: LNode) => (n.tag === "table" ? { left: 0, right: 900 } : { left: 0, right: 300 }),
  scrollWidth: () => 900,
  clientWidth: () => 300,
};

describe("runLayoutReport", () => {
  const root = () => el("main", "", [el("table", "", [el("tbody", "", [el("tr", "", [el("td", "Plant 4 visit")])])])]);

  it("opens 390 then desktop, and reports the first element and a sideways scroll", async () => {
    const widths: number[] = [];
    const r = await runLayoutReport(async (w) => { widths.push(w); return { root: root(), dispose: () => {} }; }, WIDE);
    expect(widths).toEqual([MOBILE_WIDTH, DESKTOP_WIDTH]);
    expect(r.mobile_390.first_element.kind).toBe("table");
    expect(r.desktop.first_element.kind).toBe("table");
    expect(r.mobile_390.scroll_x).toBe(true);
    expect(r.mobile_390.scroll_x_outside_table).toBe(false);
  });

  it("no empty probe: empty_states_probed is false and the list is empty", async () => {
    const r = await runLayoutReport(async () => ({ root: root(), dispose: () => {} }), WIDE);
    for (const v of [r.mobile_390, r.desktop]) {
      expect(v.empty_states_probed).toBe(false);
      expect(v.empty_states).toEqual([]);
    }
  });

  it("disposes each page", async () => {
    let disposed = 0;
    await runLayoutReport(async () => ({ root: root(), dispose: () => { disposed += 1; } }), WIDE);
    expect(disposed).toBe(2);
  });

  it("disposes the page when the measure throws", async () => {
    let disposed = 0;
    const bad: Measure = { ...WIDE, clientWidth: () => { throw new Error("x"); } };
    await expect(runLayoutReport(async () => ({ root: root(), dispose: () => { disposed += 1; } }), bad)).rejects.toThrow();
    expect(disposed).toBe(1);
  });
});

describe("the probe key", () => {
  it("is read from the query", () => {
    expect(probeRequested("pkg=a&layout_report=1")).toBe(true);
    expect(probeRequested("pkg=a")).toBe(false);
    expect(probeRequested("layout_report=0")).toBe(false);
  });

  it("the frame URL has no probe key", () => {
    expect(frameUrl("http://localhost:3101/studio/package-preview?pkg=a&layout_report=1&page=home"))
      .toBe("http://localhost:3101/studio/package-preview?pkg=a&page=home");
  });
});
