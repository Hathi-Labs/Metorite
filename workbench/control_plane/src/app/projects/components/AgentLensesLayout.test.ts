/**
 * AMR-21 (task 4379): "Map | List" on the desktop Agents map, under All.
 * List draws the foldable outline at full width. The phone keeps its outline
 * and shows no switch.
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { chatScope } from "@/lib/sessions";

import { buildLensModel } from "../lib/agentLenses";
import { BEN, fleet } from "../lib/agentLensesFixtures";
import { layoutKey } from "../lib/agentMapLayout";
import { OPEN_TREE, wholeTree } from "../lib/agentTree";
import { AgentLenses, type AgentLensesProps, FIND_LABEL, LAYOUT_SWITCH_LABEL } from "./AgentLenses";
import { AgentsOutline } from "./AgentsOutline";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const lenses = (over: Partial<AgentLensesProps> = {}) =>
  renderToStaticMarkup(
    createElement(AgentLenses, {
      read: { kind: "ready", map: fleet() },
      onOpenTask: () => {},
      emptyCopy: "Nothing here.",
      nowMs: NOW,
      phone: false,
      viewerEmail: BEN.email,
      ...over,
    }),
  );
/** The markup of the toolbar, up to the program strip. */
const toolbar = (out: string) => out.slice(out.indexOf('role="toolbar"'), out.indexOf('data-agent-program="map"'));
const count = (out: string, needle: string) => out.split(needle).length - 1;

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Map | List on the desktop (AMR-21)", () => {
  it("sits beside Active and All, under All only, and starts on Map", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    expect(all).toContain(`aria-label="${LAYOUT_SWITCH_LABEL}"`);
    expect(all).toContain('data-agent-layout-switch="map"');
    expect(all.indexOf(LAYOUT_SWITCH_LABEL)).toBeGreaterThan(all.indexOf('aria-label="Agents shown"'));
    expect(all.indexOf(LAYOUT_SWITCH_LABEL)).toBeLessThan(all.indexOf('aria-label="Collapse all"'));
    // Under Active the map is the summary, and no outline of it exists.
    expect(toolbar(lenses())).not.toContain(LAYOUT_SWITCH_LABEL);
    expect(toolbar(lenses({ initialLayout: "list" }))).not.toContain(LAYOUT_SWITCH_LABEL);
  });

  it("uses the shared ModeSwitch, so it is the control of Active and All", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    const at = all.indexOf("data-agent-layout-switch");
    const sw = all.slice(at, all.indexOf("</span>", all.indexOf("List", at)) + 7);
    expect(sw).toContain('role="group"');
    expect(sw).toMatch(/aria-pressed="true"[^>]*>[\s\S]*Map/);
  });

  it("draws the canvas under Map, and no outline", () => {
    const out = lenses({ initialMode: "all", initialLayout: "map" });
    expect(out).toContain('data-agent-graph=""');
    expect(out).not.toContain('data-agent-outline=""');
  });

  it("draws the outline under List at full width, and no canvas control", () => {
    const out = lenses({ initialMode: "all", initialLayout: "list" });
    expect(out).toContain('data-agent-outline=""');
    expect(out).toContain('data-agent-outline-row="person"');
    expect(out).toContain("data-agent-outline-chevron");
    expect(out).toContain('data-agent-layout-switch="list"');
    // No canvas: no Fit, zoom, legend or minimap.
    expect(out).not.toContain('data-agent-graph=""');
    expect(out).not.toContain('aria-label="Map controls"');
    expect(out).not.toContain('aria-label="Zoom in"');
    expect(out).not.toContain("data-agent-minimap-toggle");
    // One Find, one "Collapse all" and one "Group by machine": the toolbar's. The outline draws no tools of its own.
    expect(count(out, `aria-label="${FIND_LABEL}"`)).toBe(1);
    expect(count(out, 'aria-label="Collapse all"')).toBe(1);
    expect(count(out, 'aria-label="Group by machine"')).toBe(1);
    expect(out).not.toContain("data-agent-outline-group-machine");
    // The program strip, the scale group and the ended pill stay: they filter the list too.
    expect(out).toContain('data-agent-program="map"');
    // Under Active, List changes nothing: the summary map draws.
    expect(lenses({ initialLayout: "list" })).toContain('data-agent-graph=""');
  });

  it("gives the list the folds, Find, Group by machine and details of the canvas", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const list = source.slice(source.indexOf(") : listOn && shape ? ("), source.indexOf("<AgentGraphLens"));
    // The tree is THE shape of the canvas, so Group by machine and every filter hold.
    expect(list).toContain("tree={shape}");
    expect(source).toMatch(/const shape = useMemo\(\s*\(\) => \(treeOn && model \? wholeTree\(model, \{ \.\.\.shapeOptions, byMachine \}\) : null\)/);
    expect(list).toContain("folds={treeFolds}");
    expect(list).toContain("find={find}");
    expect(list).toContain("onFold={onOutlineFold}");
    // A row opens the same details dock as a card.
    expect(list).toContain("onOpenSession={openSession}");
    expect(list).toContain("selectedId={selected}");
    // A fold of the list that hides the open session closes its details, as on the canvas.
    const fold = source.slice(source.indexOf("const onOutlineFold = useCallback"), source.indexOf("/** AMR-20: the host chip"));
    expect(fold).toContain("toggleFold(treeFolds, shape, id, deep)");
    expect(fold).toContain("dropSelection");
  });

  it("marks the row of the open session, as the canvas marks its card", () => {
    const model = buildLensModel(fleet(), new Map(), BEN);
    const tree = wholeTree(model, { person: "", ended: { ids: new Set(), open: true }, me: BEN.email });
    const out = renderToStaticMarkup(
      createElement(AgentsOutline, {
        tree,
        folds: OPEN_TREE,
        subs: null,
        find: "",
        onFind: () => {},
        onFold: () => {},
        onCollapseAll: () => {},
        onExpandAll: () => {},
        onOpenSession: () => {},
        nameOf: (e: string) => e,
        tools: false,
        selectedId: "boss",
      }),
    );
    expect(count(out, 'aria-selected="true"')).toBe(1);
    expect(out).toMatch(/<li[^>]*aria-selected="true"[^>]*data-agent-outline-row="orch"[^>]*data-agent-outline-selected=""[^>]*class="[^"]*bg-primary\/10/);
    // `tools={false}`: no row of Find and folds.
    expect(out).not.toContain('aria-label="Collapse all"');
    expect(out).not.toContain("<input");
  });

  it("reads the kept choice of the account on a reload, and another account keeps its own", () => {
    const data = new Map<string, string>();
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (k: string) => data.get(k) ?? null,
        setItem: (k: string, v: string) => void data.set(k, v),
      },
    });
    // With no org in the access read, the scope is "<email>|".
    data.set(layoutKey(chatScope(BEN.email, null)) as string, "list");
    expect(lenses({ initialMode: "all" })).toContain('data-agent-outline=""');
    const other = lenses({ initialMode: "all", viewerEmail: "ana@x.test" });
    expect(other).not.toContain('data-agent-outline=""');
    expect(other).toContain('data-agent-graph=""');
  });
});

describe("the phone keeps the list only (AMR-21)", () => {
  it("draws the outline under All, with its own tools, and no Map | List switch", () => {
    const out = lenses({ phone: true, initialMode: "all", initialLayout: "map" });
    expect(out).toContain('data-agent-outline=""');
    expect(out).not.toContain(LAYOUT_SWITCH_LABEL);
    expect(out).not.toContain("data-agent-layout-switch");
    expect(out).not.toContain('data-agent-graph=""');
    // The phone outline keeps its own Find and folds.
    expect(out).toContain('aria-label="Collapse all"');
    expect(out).toContain("data-agent-outline-group-machine");
  });
});
