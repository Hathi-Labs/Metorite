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
import { byMachineKey, layoutKey } from "../lib/agentMapLayout";
import { FOLDED_TREE, OPEN_TREE, outlineRows, wholeTree } from "../lib/agentTree";
import { type OutlineRow } from "../lib/agentTree";
import { AgentLenses, type AgentLensesProps, FIND_LABEL, LAYOUT_SWITCH_LABEL, LAYOUT_WORD } from "./AgentLenses";
import { AgentsOutline, type AgentsOutlineProps, firstMatchId, rowPicked, rowPress, scrollTarget } from "./AgentsOutline";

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
  it("sits beside Active and All, under Active and under All, and starts on Map (AMR-23)", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    expect(all).toContain(`aria-label="${LAYOUT_SWITCH_LABEL}"`);
    expect(all).toContain('data-agent-layout-switch="map"');
    expect(all.indexOf(LAYOUT_SWITCH_LABEL)).toBeGreaterThan(all.indexOf('aria-label="Agents shown"'));
    expect(all.indexOf(LAYOUT_SWITCH_LABEL)).toBeLessThan(all.indexOf('aria-label="Collapse all"'));
    // AMR-23: Active draws the same map of the live agents, so it holds the same switch.
    const active = toolbar(lenses());
    expect(active).toContain(`aria-label="${LAYOUT_SWITCH_LABEL}"`);
    expect(active).toContain('data-agent-layout-switch="map"');
    expect(toolbar(lenses({ initialLayout: "list" }))).toContain('data-agent-layout-switch="list"');
  });

  it("uses the shared ModeSwitch, so it is the control of Active and All", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    const at = all.indexOf("data-agent-layout-switch");
    const sw = all.slice(at, all.indexOf("</span>", all.indexOf("List", at)) + 7);
    expect(sw).toContain('role="group"');
    expect(sw).toMatch(/aria-pressed="true"[^>]*>[\s\S]*Map/);
  });

  it("keeps the toolbar one row: Map and List hide their words below 64 rem, and no empty cue slot", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    // 80 rem: at 1600 with the question pager, the switch adds no row.
    expect(LAYOUT_WORD).toBe("@max-[80rem]:sr-only");
    // Each side keeps its word as its name, and its title as its tip.
    expect(all).toContain(`<span class="${LAYOUT_WORD}">Map</span>`);
    expect(all).toContain(`<span class="${LAYOUT_WORD}">List</span>`);
    expect(all).toMatch(/title="The map of cards and lines"/);
    // With no new choice loading, the live region takes no width.
    expect(all).toMatch(/<span aria-live="polite" class="sr-only"><\/span>/);
    expect(all).not.toMatch(/aria-live="polite"[^>]*\bw-16\b/);
    // While a new choice loads, the cue shows its words.
    const loading = toolbar(lenses({ initialMode: "all", read: { kind: "ready", map: fleet(), stale: true } }));
    expect(loading).toMatch(/data-agent-loading-cue=""[^>]*class="shrink-0[^"]*"[^>]*>Loading…</);
  });

  it("gives each control that can show its icon alone a tip", () => {
    const all = toolbar(lenses({ initialMode: "all" }));
    expect(all).toMatch(/<button[^>]*aria-label="Collapse all"[^>]*title="Collapse all"|<button[^>]*title="Collapse all"[^>]*aria-label="Collapse all"/);
    expect(all).toMatch(/<button[^>]*aria-label="Expand all"[^>]*title="Expand all"|<button[^>]*title="Expand all"[^>]*aria-label="Expand all"/);
    // The switch has no visible word below 40 rem: its label carries the tip.
    expect(all).toMatch(/<label[^>]*title="Group by machine"[^>]*data-agent-group-machine=""/);
    // The pager draws only when a question waits, so the source holds its tip.
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain('<Button variant="ghost" size="sm" className={TIGHT_PAD} title={NEEDS_YOU_TIP} onClick={() => goQuestion(0)}>');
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
    // AMR-23: Active draws the same outline, over the live agents only.
    const active = lenses({ initialLayout: "list" });
    expect(active).toContain('data-agent-outline=""');
    expect(active).not.toContain('data-agent-graph=""');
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
    expect(list).toContain("selectedId={selectionNodeId(selection)}");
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
        selectedId: "s:boss",
        bounded: true,
      }),
    );
    expect(count(out, 'aria-selected="true"')).toBe(1);
    // The desktop rows keep a sensible width, and the scroll area stays full width.
    expect(out).toMatch(/class="max-w-3xl" data-agent-outline-body=""/);
    expect(out).toMatch(/<section[^>]*data-agent-outline=""[^>]*class="min-h-0 flex-1 overflow-y-auto/);
    // The selected row has room at its right, and each row wears the one focus ring.
    expect(out).toMatch(/data-agent-outline-selected=""[^>]*class="[^"]* pr-2 bg-primary\/10"/);
    expect(out).toContain("cc-link");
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

  it("shows the machine level by default on Map and List, and a kept OFF of the account wins (AMR-20d)", () => {
    // No kept choice: the switch is on, and the List draws the machine rows.
    // A static render draws no node of the canvas, so the switch stands for it.
    const on = /data-agent-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="true"/;
    expect(toolbar(lenses({ initialMode: "all", initialLayout: "map" }))).toMatch(on);
    expect(lenses({ initialMode: "all", initialLayout: "list" })).toContain('data-agent-outline-row="machine"');
    const data = new Map<string, string>();
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (k: string) => data.get(k) ?? null,
        setItem: (k: string, v: string) => void data.set(k, v),
      },
    });
    data.set(byMachineKey(chatScope(BEN.email, null)) as string, "off");
    const map = lenses({ initialMode: "all", initialLayout: "map" });
    expect(toolbar(map)).toMatch(/data-agent-group-machine=""[^>]*>\s*<button[^>]*role="switch"[^>]*aria-checked="false"/);
    expect(lenses({ initialMode: "all", initialLayout: "list" })).not.toContain('data-agent-outline-row="machine"');
    // Another account on the same browser keeps the default.
    expect(toolbar(lenses({ initialMode: "all", initialLayout: "map", viewerEmail: "ana@x.test" }))).toMatch(on);
    expect(lenses({ initialMode: "all", initialLayout: "list", viewerEmail: "ana@x.test" })).toContain('data-agent-outline-row="machine"');
    // The switch and "N machines" keep the choice through the account key.
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain("writeByMachine(accountScope, next)");
    expect(source).toContain("<Switch checked={byMachine} onChange={pickByMachine} label={GROUP_BY_MACHINE_LABEL} />");
    expect(source).toContain("onByMachine={pickByMachine}");
  });
});

const model = () => buildLensModel(fleet(), new Map(), BEN);
const rowsOf = (find = "") => {
  const tree = wholeTree(model(), { person: "", ended: { ids: new Set(), open: true }, me: BEN.email });
  return { tree, rows: outlineRows(tree, OPEN_TREE, { find, nameOf: (e: string) => e, subs: null }) };
};
const outline = (over: Partial<AgentsOutlineProps>) =>
  renderToStaticMarkup(
    createElement(AgentsOutline, {
      tree: rowsOf().tree,
      folds: OPEN_TREE,
      subs: null,
      find: "",
      onFind: () => {},
      onFold: () => {},
      onCollapseAll: () => {},
      onExpandAll: () => {},
      onOpenSession: () => {},
      nameOf: (e: string) => e,
      ...over,
    }),
  );

describe("a person or a machine row on the desktop List (AMR-21)", () => {
  const person = { id: "p:ana@x.test", depth: 0, kind: "person", person: "ana@x.test", sessions: [], machines: 0, unnamed: 0, folded: false } as OutlineRow;
  const machine = { id: "m:1", depth: 1, kind: "machine", label: "box", place: {}, sessions: [], folded: false } as unknown as OutlineRow;

  it("opens the details on the desktop, and folds on the phone", () => {
    expect(rowPress(person, true)).toBe("details");
    expect(rowPress(machine, true)).toBe("details");
    expect(rowPress(person, false)).toBe("fold");
    expect(rowPress(machine, false)).toBe("fold");
    const { rows } = rowsOf();
    const agent = rows.find((r) => r.kind === "orch" || r.kind === "agent") as OutlineRow;
    expect(rowPress(agent, true)).toBe("session");
    expect(rowPress(agent, false)).toBe("session");
  });

  it("shows the selected row for every kind that a selection lights", () => {
    expect(rowPicked(person, "p:ana@x.test")).toBe(true);
    expect(rowPicked(machine, "m:1")).toBe(true);
    expect(rowPicked(person, null)).toBe(false);
    const out = outline({ selectedId: "p:ana@x.test", onOpenRow: () => {} });
    expect(out).toMatch(/<li[^>]*aria-selected="true"[^>]*data-agent-outline-row="person"/);
    expect(count(out, 'aria-selected="true"')).toBe(1);
  });

  it("selects the rows of the agents of a machine that the Machines panel picked (MCAP-3 on the List)", () => {
    expect(rowPicked(person, null, new Set(["p:ana@x.test"]))).toBe(true);
    expect(rowPicked(person, null, new Set(["s:other"]))).toBe(false);
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const list = source.slice(source.indexOf(") : listOn && shape ? ("), source.lastIndexOf("<AgentGraphLens"));
    expect(list).toContain("selectedIds={selectionNodeIds(model, selection, machinesOpen, pickedMachine)}");
  });

  it("gives the list the dock of the canvas: a person row opens its person, a machine row its machine card (AMR-20d)", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const row = source.slice(source.indexOf("const onOutlineRow = useCallback"), source.indexOf("/** AMR-20: the host chip"));
    expect(row).toContain('setSelection({ kind: "person", person: row.person })');
    expect(row).toContain("setSelection(machineNodeSelection(row.sessions[0].person, row.sessions))");
    // The canvas does the same for a machine node.
    const pick = source.slice(source.indexOf("const onPick = useCallback"), source.indexOf("const onOutlineFold"));
    expect(pick).toContain("setSelection(machineNodeSelection(node.person, node.sessions))");
    const list = source.slice(source.indexOf(") : listOn && shape ? ("), source.indexOf("<AgentGraphLens"));
    expect(list).toContain("onOpenRow={onOutlineRow}");
    expect(list).toContain("selectedId={selectionNodeId(selection)}");
    // The phone outline gets no onOpenRow, so a tap there still folds.
    const phone = source.slice(source.indexOf("if (phone) {"), source.indexOf("const inScope = scope"));
    expect(phone).not.toContain("onOpenRow");
  });
});

describe("the List scrolls a jump and a Find into view (AMR-21)", () => {
  const none = { n: null, find: "" };

  it("scrolls the row of a new jump once, as the canvas centres its card", () => {
    const { rows } = rowsOf();
    const first = scrollTarget(rows, { id: "s:sub", n: 1 }, "", none);
    expect(first.id).toBe("s:sub");
    // The same jump again, as on a 30 s refresh: no scroll.
    expect(scrollTarget(rows, { id: "s:sub", n: 1 }, "", first.done).id).toBeNull();
    // A new jump scrolls again.
    expect(scrollTarget(rows, { id: "s:boss", n: 2 }, "", first.done).id).toBe("s:boss");
    // A row that is not drawn yet waits: the jump stays pending.
    const pending = scrollTarget(rows, { id: "s:gone", n: 3 }, "", first.done);
    expect(pending.id).toBeNull();
    expect(pending.done.n).toBe(1);
  });

  it("scrolls to the first match of a new Find once, and a refresh does not move it", () => {
    const { rows } = rowsOf("solo");
    expect(firstMatchId(rows, "solo")).toBe("s:solo");
    const first = scrollTarget(rows, null, "solo", none);
    expect(first.id).toBe("s:solo");
    expect(scrollTarget(rows, null, "solo", first.done).id).toBeNull();
    // A plain click changes no jump and no Find, so the list stays.
    expect(scrollTarget(rows, null, "", none).id).toBeNull();
    // A cleared Find scrolls again when the member types it again.
    const cleared = scrollTarget(rows, null, "", first.done);
    expect(scrollTarget(rows, null, "solo", cleared.done).id).toBe("s:solo");
  });

  it("never replays an old jump: Map and back, Active and All, a Find cleared, a fold and an unfold", () => {
    // The memory outlives each new mount of the outline, as `listScrolled` in AgentLenses does.
    const { rows } = rowsOf();
    const jump = { id: "s:sub", n: 1 };
    let done = scrollTarget(rows, jump, "", none).done;
    expect(done.n).toBe(1);
    // Map and back, then Active and All: a new outline, the same jump, the same memory.
    expect(scrollTarget(rows, jump, "", done).id).toBeNull();
    expect(scrollTarget(rows, jump, "", done).id).toBeNull();
    // A Find with no match, then cleared.
    const miss = scrollTarget(rowsOf("zzz").rows, jump, "zzz", done);
    expect(miss.id).toBeNull();
    done = miss.done;
    const clear = scrollTarget(rows, jump, "", done);
    expect(clear.id).toBeNull();
    done = clear.done;
    // A fold hides the row, then an unfold draws it again.
    const foldedRows = outlineRows(rowsOf().tree, FOLDED_TREE, { find: "", nameOf: (e: string) => e, subs: null });
    expect(foldedRows.some((r) => r.id === "s:sub")).toBe(false);
    const folded = scrollTarget(foldedRows, jump, "", done);
    expect(folded.id).toBeNull();
    expect(scrollTarget(rows, jump, "", folded.done).id).toBeNull();
  });

  it("keeps the memory in the view that owns the jump, and scrolls only on the desktop", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain('const listScrolledRef = useRef<ListScrolled>({ n: null, find: "" });');
    const list = source.slice(source.indexOf(") : listOn && shape ? ("), source.indexOf("<AgentGraphLens"));
    expect(list).toContain("scrolled={listScrolled}");
    // The phone outline gets no memory, so it scrolls nothing, as before AMR-21.
    const phone = source.slice(source.indexOf("if (phone) {"), source.indexOf("const inScope = scope"));
    expect(phone).not.toContain("scrolled=");
    const outlineSource = readFileSync(new URL("./AgentsOutline.tsx", import.meta.url), "utf-8");
    expect(outlineSource).toContain("if (!scrolled) return;");
    expect(outlineSource).not.toMatch(/useRef<\{ n: number/);
  });

  it("runs from the trigger of the canvas, the focus of a jump", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const list = source.slice(source.indexOf(") : listOn && shape ? ("), source.indexOf("<AgentGraphLens"));
    expect(list).toContain("focus={focus}");
    const outlineSource = readFileSync(new URL("./AgentsOutline.tsx", import.meta.url), "utf-8");
    expect(outlineSource).toContain("scrollTarget(");
    expect(outlineSource).toContain("scrolled.read(),");
    expect(outlineSource).toContain('{ block: "center" }');
    // A row click only selects: it sets no focus, so it scrolls nothing.
    const open = source.slice(source.indexOf("const openSession = useCallback"), source.indexOf("const openSession = useCallback") + 200);
    expect(open).not.toContain("setFocus");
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
