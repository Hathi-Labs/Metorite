/**
 * LOOK-4b-2. The browser run of the layout report, with the measure injected. Node has no DOM,
 * so a small fake element stands in for the element that `fromDom` reads.
 *
 * Mutation 1: return [] and not null when the empty pass throws. "a failed empty pass" turns red.
 * Mutation 2: swap the two widths in runLayoutReport. "opens 390 then desktop" turns red.
 * Mutation 3: drop `page.dispose()` from a finally block. "disposes each page" turns red.
 * Mutation 4: drop the delete in frameUrl. "the frame URL has no probe key" turns red.
 * Mutation 5: drop `framed &&` in emptyProbeOn. "a page at the top ignores the key" turns red.
 * Mutation 7: return the found list even with no marked view. "an empty frame with no marked view" turns red.
 * Mutation 6: let emptyDoor read through the real door. "the empty door reads no rows" turns red.
 */
import { describe, expect, it } from "vitest";
import type { StudioDataDoor } from "./dataDoor";
import {
  DESKTOP_WIDTH, MOBILE_WIDTH, draftProbeOn, emptyDoor, emptyProbeOn, frameUrl, probeRequested, runLayoutReport,
} from "./layoutProbe";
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

  // The empty pass of one table view: the shared empty box, with one sentence and one action.
  const emptyRoot = () => el("main", "", [
    el("div", "", [
      el("div", "", [el("p", "No visits yet."), el("button", "Add a visit")], { "data-empty-state": "" }),
    ], { "data-probe-view": "visits" }),
  ]);
  const opener = (log: string[] = []) => async (w: number, empty?: boolean) => {
    log.push(`${w}${empty ? " empty" : ""}`);
    return { root: empty ? emptyRoot() : root(), dispose: () => {} };
  };

  it("opens 390 then desktop, and reports the first element and a sideways scroll", async () => {
    const log: string[] = [];
    const r = await runLayoutReport(opener(log), WIDE);
    expect(log).toEqual([`${MOBILE_WIDTH} empty`, `${MOBILE_WIDTH}`, `${DESKTOP_WIDTH} empty`, `${DESKTOP_WIDTH}`]);
    expect(r.mobile_390.first_element.kind).toBe("table");
    expect(r.desktop.first_element.kind).toBe("table");
    expect(r.mobile_390.scroll_x).toBe(true);
    expect(r.mobile_390.scroll_x_outside_table).toBe(false);
  });

  it("the empty pass gives empty_states_probed true and one row for each view", async () => {
    const r = await runLayoutReport(opener(), WIDE);
    for (const v of [r.mobile_390, r.desktop]) {
      expect(v.empty_states_probed).toBe(true);
      expect(v.empty_states).toEqual([{ view_id: "visits", sentences: 1, actions: 1 }]);
    }
    // The empty pass changes no other key: the first element still comes from the page with rows.
    expect(r.desktop.first_element.kind).toBe("table");
  });

  it("an empty frame with no marked view is not probed (check 6 stays not_measured)", async () => {
    const r = await runLayoutReport(async () => ({ root: root(), dispose: () => {} }), WIDE);
    for (const v of [r.mobile_390, r.desktop]) {
      expect(v.empty_states_probed).toBe(false);
      expect(v.empty_states).toEqual([]);
    }
  });

  it("a failed empty pass: empty_states_probed is false and the list is empty", async () => {
    const r = await runLayoutReport(async (_w, empty) => {
      if (empty) throw new Error("The page did not settle.");
      return { root: root(), dispose: () => {} };
    }, WIDE);
    for (const v of [r.mobile_390, r.desktop]) {
      expect(v.empty_states_probed).toBe(false);
      expect(v.empty_states).toEqual([]);
    }
  });

  it("disposes each page", async () => {
    let disposed = 0;
    await runLayoutReport(async () => ({ root: root(), dispose: () => { disposed += 1; } }), WIDE);
    expect(disposed).toBe(4);
  });

  it("disposes the page when the measure throws", async () => {
    let disposed = 0;
    const bad: Measure = { ...WIDE, clientWidth: () => { throw new Error("x"); } };
    await expect(runLayoutReport(async () => ({ root: root(), dispose: () => { disposed += 1; } }), bad)).rejects.toThrow();
    // The empty pass of 390 px, then the page that throws.
    expect(disposed).toBe(2);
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
      .toBe("http://localhost:3101/studio/package-preview?pkg=a&page=home&layout_draft=1");
  });

  it("the frame URL of the empty pass holds the empty key once", () => {
    expect(frameUrl("http://localhost:3101/studio/package-preview?pkg=a&layout_report=1&layout_probe=empty", true))
      .toBe("http://localhost:3101/studio/package-preview?pkg=a&layout_draft=1&layout_probe=empty");
    expect(frameUrl("http://localhost:3101/studio/package-preview?pkg=a&layout_probe=empty"))
      .toBe("http://localhost:3101/studio/package-preview?pkg=a&layout_draft=1");
  });

  // STU-RUN-2 (task 6019). Mutation: drop `framed &&` in `draftProbeOn`. A member could then open the draft. Red.
  it("draws the draft in a frame of the probe only", () => {
    expect(draftProbeOn("pkg=a&layout_draft=1", true)).toBe(true);
    expect(draftProbeOn("pkg=a&layout_draft=1", false)).toBe(false);
    expect(draftProbeOn("pkg=a", true)).toBe(false);
  });
});

describe("the empty pass", () => {
  it("is on only in a frame, with the empty key", () => {
    expect(emptyProbeOn("pkg=a&layout_probe=empty", true)).toBe(true);
    expect(emptyProbeOn("pkg=a", true)).toBe(false);
    expect(emptyProbeOn("pkg=a&layout_probe=full", true)).toBe(false);
  });

  it("a page at the top ignores the key", () => {
    expect(emptyProbeOn("pkg=a&layout_probe=empty", false)).toBe(false);
  });

  it("the empty door reads no rows, runs no action, and has its own cache scope", async () => {
    const calls: string[] = [];
    const real: StudioDataDoor = {
      scope: "app1:draft",
      read: async (s) => { calls.push(s.action); return [{ id: "r1" }]; },
      run: async (a) => { calls.push(a); return { ok: true }; },
    };
    const door = emptyDoor(real);
    expect(await door.read({ action: "object:visit.list" })).toEqual([]);
    expect((await door.run("object:visit.create", {})).ok).toBe(false);
    expect(door.scope).not.toBe(real.scope);
    expect(calls).toEqual([]);
  });
});
