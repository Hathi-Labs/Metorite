/**
 * LOOK-4b. The TS builder of the layout report, pinned against the Python model.
 *
 * The shared fixture tests/fixtures/studio_look_layout.json holds a page with an overflow and a
 * sideways scroll. The pytest tests/unit/test_studio_look_layout.py runs check_look on its report.
 *
 * Mutation 1: drop the `!inStrip(el)` test in countOverflow. "the fixture page" turns red.
 * Mutation 2: set scroll_x_outside_table to the value of scroll_x. "a strip is no outside scroll" turns red.
 * Mutation 4: drop `|| inAction(el)` in firstElement. "a title, a tab and a control label" turns red.
 * Mutation 5: drop `&& titlesTable(el, root)`. "the first text run" (the Hello there case) turns red.
 * Mutation 3: rename a key of ViewportReport. "same keys as the Python model" turns red.
 * Mutation 6: drop the `seen` test in emptyProbes. "the empty states of the empty pass" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  buildLayoutReport, buildViewportReport, emptyProbes, type EmptyProbe, type LNode, type Measure,
} from "./layoutReport";

type M = { left?: number; right?: number; scrollWidth?: number; clientWidth?: number };
const fx = JSON.parse(
  readFileSync(new URL("../../../../../tests/fixtures/studio_look_layout.json", import.meta.url), "utf8"),
) as {
  html: string;
  empty_probe: { view_id: string; selector: string }[];
  viewports: Record<"mobile_390" | "desktop", { measures: Record<string, M> }>;
  report: Record<string, Record<string, unknown>>;
};

/** A parser for the plain tags of the fixture. No void tags. jsdom is not a dependency. */
function parse(html: string): LNode {
  const root: LNode = { tag: "#", attrs: {}, ownText: "", text: "", children: [], parent: null };
  let cur = root;
  for (const tok of html.match(/<[^>]+>|[^<]+/g) ?? []) {
    if (tok.startsWith("</")) {
      cur = cur.parent as LNode;
    } else if (tok.startsWith("<")) {
      const m = /^<([a-z0-9]+)([^>]*)>$/.exec(tok) as RegExpExecArray;
      const attrs: Record<string, string> = {};
      for (const a of m[2].matchAll(/([a-z-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] ?? "";
      const n: LNode = { tag: m[1], attrs, ownText: "", text: "", children: [], parent: cur };
      cur.children.push(n);
      cur = n;
    } else {
      cur.ownText = `${cur.ownText} ${tok}`.trim();
    }
  }
  const fill = (n: LNode): string => {
    n.text = [n.ownText, ...n.children.map(fill)].filter(Boolean).join(" ");
    return n.text;
  };
  fill(root);
  return root.children[0];
}

function find(n: LNode, pred: (x: LNode) => boolean): LNode | null {
  if (pred(n)) return n;
  for (const c of n.children) {
    const f = find(c, pred);
    if (f) return f;
  }
  return null;
}

function measureOf(table: Record<string, M>, root: LNode): Measure {
  const row = (n: LNode): M => table[n.attrs["data-m"] ?? ""] ?? {};
  const right = (n: LNode): number => row(n).right ?? (n.parent ? right(n.parent) : (row(root).right ?? 0));
  return {
    rect: (n) => ({ left: row(n).left ?? 0, right: right(n) }),
    scrollWidth: (n) => row(n).scrollWidth ?? 0,
    clientWidth: (n) => row(n).clientWidth ?? 0,
  };
}

function build(name: "mobile_390" | "desktop") {
  const root = parse(fx.html);
  const probes: EmptyProbe[] = fx.empty_probe.map((p) => ({
    viewId: p.view_id,
    node: find(root, (n) => `[data-m=${n.attrs["data-m"]}]` === p.selector) as LNode,
  }));
  return buildViewportReport(root, measureOf(fx.viewports[name].measures, root), probes);
}

describe("layout report builder", () => {
  it("the fixture page gives the shared report", () => {
    expect(build("mobile_390")).toEqual(fx.report.mobile_390);
    expect(build("desktop")).toEqual(fx.report.desktop);
  });

  it("same keys as the Python model", () => {
    const r = buildLayoutReport(build("mobile_390"), build("desktop"));
    expect(Object.keys(r).sort()).toEqual(["desktop", "mobile_390"]);
    expect(Object.keys(r.desktop).sort()).toEqual(
      ["empty_states", "empty_states_probed", "first_element", "overflow_nodes", "scroll_x", "scroll_x_outside_table", "stat_tiles"],
    );
    expect(Object.keys(r.desktop.first_element).sort()).toEqual(["kind", "text"]);
    expect(Object.keys(r.desktop.empty_states[0]).sort()).toEqual(["actions", "sentences", "view_id"]);
  });

  it("a strip is no outside scroll", () => {
    const root = parse(`<main data-m="root"><div data-table-strip="" data-m="s"><span data-m="w">Wide cell</span></div></main>`);
    const table = { root: { right: 390, scrollWidth: 600, clientWidth: 390 }, s: { right: 600 }, w: { right: 700 } };
    const r = buildViewportReport(root, measureOf(table, root), null);
    expect(r.scroll_x).toBe(true);
    expect(r.scroll_x_outside_table).toBe(false);
    expect(r.overflow_nodes).toBe(0);
  });

  it("no probe gives probed false, and an empty probe gives probed true", () => {
    const root = parse(`<main data-m="root"><p>Hello there</p></main>`);
    const m = measureOf({ root: { right: 390, scrollWidth: 390, clientWidth: 390 } }, root);
    expect(buildViewportReport(root, m, null).empty_states_probed).toBe(false);
    const r = buildViewportReport(root, m, []);
    expect(r.empty_states_probed).toBe(true);
    expect(r.first_element).toEqual({ kind: "text", text: "Hello there" });
  });

  it("the empty states of the empty pass: one row for each marked view with an empty box", () => {
    const root = parse(`<main data-m="root">
      <div data-probe-view="visits"><div data-empty-state=""><p>No visits yet.</p><button>Add a visit</button></div></div>
      <div data-probe-view="visits"><div data-empty-state=""><p>Twice.</p></div></div>
      <div data-probe-view="form"><form><button>Save</button></form></div>
      <div data-probe-view="stats"><section><div data-empty-state=""><p>No stats yet.</p><p>Add a record.</p></div></section></div>
    </main>`);
    const probes = emptyProbes(root);
    expect(probes.map((p) => p.viewId)).toEqual(["visits", "stats"]);
    const r = buildViewportReport(root, measureOf({ root: { right: 390, scrollWidth: 390, clientWidth: 390 } }, root), probes);
    expect(r.empty_states).toEqual([
      { view_id: "visits", sentences: 1, actions: 1 },
      { view_id: "stats", sentences: 2, actions: 0 },
    ]);
  });

  it("a number first element", () => {
    const root = parse(`<main data-m="root"><span data-stat-value="">1,240</span></main>`);
    const r = buildViewportReport(root, measureOf({ root: { right: 390, scrollWidth: 390, clientWidth: 390 } }, root), null);
    expect(r.first_element.kind).toBe("number");
  });

  it("a title, a tab and a control label do not come before a table (LOOK-4b-2)", () => {
    const root = parse(`<main data-m="root"><button><span>All visits</span></button><div><span>Visit</span><div><table><tbody><tr><td>Plant 4 visit</td></tr></tbody></table></div></div></main>`);
    const r = buildViewportReport(root, measureOf({ root: { right: 390, scrollWidth: 390, clientWidth: 390 } }, root), null);
    expect(r.first_element).toEqual({ kind: "table", text: null });
  });

  it("a sentence before a table still comes first (LOOK-4b-2)", () => {
    const root = parse(`<main data-m="root"><div><p>Three visits need you today.</p><table><tbody><tr><td>Plant 4 visit</td></tr></tbody></table></div></main>`);
    const r = buildViewportReport(root, measureOf({ root: { right: 390, scrollWidth: 390, clientWidth: 390 } }, root), null);
    expect(r.first_element).toEqual({ kind: "text", text: "Three visits need you today." });
  });
});
