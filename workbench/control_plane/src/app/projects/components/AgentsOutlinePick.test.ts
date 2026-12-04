/**
 * AMR-21b (task 4744): a pick of the Machines panel under List. It scrolls to
 * its first row, marks a folded row that holds a selected agent, leaves the
 * saved folds as they are, and keeps one selection at a time.
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { buildLensModel } from "../lib/agentLenses";
import { mapOf, session } from "../lib/agentLensesFixtures";
import { type MachinesRead } from "../lib/useAgentMachines";
import {
  FOLDED_TREE,
  OPEN_TREE,
  type TreeFolds,
  isFolded,
  outlineRows,
  sessionsOfMachine,
  selectionHolders,
  toggleFold,
  wholeTree,
} from "../lib/agentTree";
import { machineSelection, selectionNodeIds } from "./AgentDetails";
import { AgentsOutline, type AgentsOutlineProps, heldWords, pickRowId, rowPicked, scrollTarget } from "./AgentsOutline";
import { MachinesBody } from "./MachinesPanel";

const FREE = { host: "Free box", host_kind: "computer", host_source: "reported" };
const OTHER = { host: "Other box", host_kind: "computer", host_source: "reported" };
const map = mapOf(
  [
    session("solo", OTHER),
    session("boss", { ...OTHER, name: "boss" }),
    session("l1", { ...FREE, state: "waiting" }),
    session("l2", FREE),
    session("l3", OTHER),
  ],
  [],
  [
    { from: "boss", to: "l1", kind: "dispatched_by" },
    { from: "boss", to: "l2", kind: "dispatched_by" },
    { from: "boss", to: "l3", kind: "dispatched_by" },
  ],
);
const model = buildLensModel(map, new Map(), { email: "ana@x.test" });
const tree = wholeTree(model, { person: "", ended: { ids: new Set(), open: true }, me: "ana@x.test" });
const nameOf = (e: string) => e;
const rowsFor = (folds: TreeFolds) => outlineRows(tree, folds, { find: "", nameOf, subs: null });
const free = { member_email: "ana@x.test", host_label: "Free box" };
const FIRST = rowsFor(OPEN_TREE).find((r) => ["s:l1", "s:l2"].includes(r.id))!.id;
const lit = selectionNodeIds(model, machineSelection(model.byId.get("l1")!), true, free);

const outline = (over: Partial<AgentsOutlineProps> = {}) =>
  renderToStaticMarkup(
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
      nameOf,
      tools: false,
      selectedIds: lit,
      ...over,
    }),
  );
const count = (out: string, needle: string) => out.split(needle).length - 1;

describe("the pick lights the agents of its machine under List", () => {
  it("lights the rows of the agents of the machine, and no other row", () => {
    expect([...lit].sort()).toEqual(["s:l1", "s:l2"]);
    const out = outline();
    expect(count(out, 'aria-selected="true"')).toBe(2);
    expect(out).not.toContain("data-agent-outline-holds");
  });
});

describe("a folded row that holds a selected agent takes the marker (AMR-21b)", () => {
  const bossFolded = toggleFold(OPEN_TREE, tree, "s:boss", false);
  const personFolded = toggleFold(OPEN_TREE, tree, "p:ana@x.test", false);

  it("counts the selected agents that the nearest folded row hides", () => {
    expect(selectionHolders(tree, OPEN_TREE, lit).size).toBe(0);
    expect([...selectionHolders(tree, bossFolded, lit)]).toEqual([["s:boss", 2]]);
    // The person is the nearest folded row when it folds too: the orchestrator hides inside it.
    expect([...selectionHolders(tree, personFolded, lit)]).toEqual([["p:ana@x.test", 2]]);
    expect([...selectionHolders(tree, FOLDED_TREE, lit)]).toEqual([["p:ana@x.test", 2]]);
    expect(selectionHolders(tree, bossFolded, new Set()).size).toBe(0);
  });

  it("changes no fold: the saved folds read the same before and after", () => {
    const before = [...bossFolded.flip];
    selectionHolders(tree, bossFolded, lit);
    expect([...bossFolded.flip]).toEqual(before);
    expect(isFolded(bossFolded, "s:boss")).toBe(true);
    const out = outline({ folds: bossFolded });
    // The branch stays folded: the lanes draw no row.
    expect(out).not.toContain('data-agent-outline-id="s:l1"');
    expect(out).toMatch(/<li[^>]*aria-expanded="false"[^>]*data-agent-outline-id="s:boss"/);
  });

  it("marks the folded row with the same tint as a selected row, and says how many", () => {
    const out = outline({ folds: bossFolded });
    const at = out.indexOf('data-agent-outline-id="s:boss"');
    const li = out.slice(out.lastIndexOf("<li", at), out.indexOf("</li>", at));
    expect(li).toContain('data-agent-outline-holds="2"');
    expect(li).toContain("bg-primary/10");
    expect(li).toContain(`${heldWords(2)} · `);
    // Marked, not selected: the row is no node of the pick.
    expect(li).toContain('aria-selected="false"');
    // The person row, when it folds, takes it instead.
    const person = outline({ folds: personFolded });
    expect(person).toContain('data-agent-outline-holds="2"');
    expect(count(person, "data-agent-outline-holds")).toBe(1);
    expect(person).toContain(heldWords(2));
  });

  it("puts the lead in the count cell of a folded machine row, the named and the unnamed one (AMR-22 cells)", () => {
    const mtree = wholeTree(model, { person: "", ended: { ids: new Set(), open: true }, me: "ana@x.test", byMachine: true });
    const machineIds = outlineRows(mtree, OPEN_TREE, { find: "", nameOf, subs: null })
      .filter((r) => r.kind === "machine")
      .map((r) => r.id);
    expect(machineIds.length).toBeGreaterThan(0);
    const folded = machineIds.reduce((f, id) => toggleFold(f, mtree, id, false), OPEN_TREE);
    const held = selectionHolders(mtree, folded, lit);
    expect(held.size).toBeGreaterThan(0);
    const out = outline({ tree: mtree, folds: folded });
    const n = [...held.values()][0];
    expect(out).toContain(`data-agent-outline-holds="${n}"`);
    expect(out).toContain(`${heldWords(n)} · `);
  });

  it("marks nothing when the row of a selected agent is drawn", () => {
    expect(count(outline(), "data-agent-outline-holds")).toBe(0);
  });
});

describe("the List scrolls to the first selected row of a pick (AMR-21b)", () => {
  const none = { n: null, find: "" };
  const ids = (folds: TreeFolds) => new Set([...lit, ...selectionHolders(tree, folds, lit).keys()]);

  it("targets the first selected row, in the order of the list", () => {
    const rows = rowsFor(OPEN_TREE);
    const at = (id: string) => rows.findIndex((r) => r.id === id);
    expect(pickRowId(rows, ids(OPEN_TREE))).toBe(FIRST);
    expect(at(FIRST)).toBe(Math.min(at("s:l1"), at("s:l2")));
  });

  it("targets the folded row that holds the agents when the branch is folded", () => {
    const folds = toggleFold(OPEN_TREE, tree, "s:boss", false);
    expect(pickRowId(rowsFor(folds), ids(folds))).toBe("s:boss");
    const person = toggleFold(OPEN_TREE, tree, "p:ana@x.test", false);
    expect(pickRowId(rowsFor(person), ids(person))).toBe("p:ana@x.test");
  });

  it("scrolls once for each pick, with the nearest block, and never replays a pick", () => {
    const rows = rowsFor(OPEN_TREE);
    const first = scrollTarget(rows, null, "", none, { n: 1, ids: ids(OPEN_TREE) });
    expect(first.id).toBe(FIRST);
    expect(first.how).toBe("pick");
    // A refresh or a click: the same pick again scrolls nothing.
    expect(scrollTarget(rows, null, "", first.done, { n: 1, ids: ids(OPEN_TREE) }).id).toBeNull();
    // A new pick scrolls again, also of the same machine.
    expect(scrollTarget(rows, null, "", first.done, { n: 2, ids: ids(OPEN_TREE) }).id).toBe(FIRST);
  });

  it("marks a pick done when no row matches, so a later render does not scroll for it", () => {
    const rows = rowsFor(OPEN_TREE);
    const miss = scrollTarget(rows, null, "", none, { n: 1, ids: new Set() });
    expect(miss.id).toBeNull();
    expect(miss.done.pick).toBe(1);
    expect(scrollTarget(rows, null, "", miss.done, { n: 1, ids: ids(OPEN_TREE) }).id).toBeNull();
  });

  it("lets a jump win over a pick, and leaves the jump and the Find as before", () => {
    const rows = rowsFor(OPEN_TREE);
    const jump = scrollTarget(rows, { id: "s:solo", n: 1 }, "", none, { n: 1, ids: ids(OPEN_TREE) });
    expect(jump.id).toBe("s:solo");
    expect(jump.how).toBe("center");
    // The pick that waited scrolls on the next render.
    expect(scrollTarget(rows, { id: "s:solo", n: 1 }, "", jump.done, { n: 1, ids: ids(OPEN_TREE) }).id).toBe(FIRST);
    const found = scrollTarget(rows, null, "solo", none);
    expect(found.id).not.toBeNull();
    expect(found.how).toBe("center");
  });

  it("keeps the old shape for a caller with no pick", () => {
    expect(scrollTarget(rowsFor(OPEN_TREE), null, "", none)).toEqual({ id: null, done: { n: null, find: "", pick: null } });
  });

  it("scrolls with the nearest block, and with no motion when the member asks for less", () => {
    const source = readFileSync(new URL("./AgentsOutline.tsx", import.meta.url), "utf-8");
    expect(source).toContain('{ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" }');
    // A row keeps room under the floating ask bar when it scrolls into view.
    expect(source).toContain("scroll-mb-20");
  });

  it("starts each pick under List only, and a pick under Map is done at once, so a later List replays none", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    const pick = source.slice(source.indexOf("const pickMachine = (m: AgentMachine)"), source.indexOf("const machinesButton"));
    expect(pick).toContain("setPickN(pickN + 1);");
    expect(pick).toContain("if (!listOn) listScrolledRef.current = { ...listScrolledRef.current, pick: pickN + 1 };");
    expect(source).toContain("pick={pickN === 0 ? null : pickN}");
  });
});

describe("one selection at a time under List, with the panel open (AMR-21b)", () => {
  const readyMachines: MachinesRead = {
    kind: "ready",
    data: {
      machines: [
        { connection_id: "c1", member_email: "ana@x.test", reported_at: "", offline: false, mem_free_mb: null, disk_free_mb: null, load_1m: null, sessions: null, sign_in_state: null, account_state: null, quota_state: null, ci_lane_busy: null, leases: {}, idle_counts: {}, host_label: "Free box" },
      ],
      offline_after_s: 180,
      truncated: false,
    },
  };
  const panel = (pickedId: string | null) =>
    renderToStaticMarkup(createElement(MachinesBody, { read: readyMachines, nowMs: Date.now(), nameOf, pickedId, onPick: () => {}, onRetry: () => {} }));

  it("selects the one row that a click opens, and not the rows of the machine", () => {
    // The click sets a session selection. The panel is open, and the machine is still picked.
    const ids = selectionNodeIds(model, { kind: "session", id: "l3" }, true, free);
    expect([...ids]).toEqual(["s:l3"]);
    const out = outline({ selectedId: "s:l3", selectedIds: ids });
    expect(count(out, 'aria-selected="true"')).toBe(1);
    expect(out).toMatch(/<li[^>]*aria-selected="true"[^>]*data-agent-outline-id="s:l3"/);
    expect(out).not.toMatch(/<li[^>]*aria-selected="true"[^>]*data-agent-outline-id="s:l1"/);
  });

  it("selects a person row alone, too", () => {
    const ids = selectionNodeIds(model, { kind: "person", person: "ana@x.test" }, true, free);
    expect(count(outline({ selectedId: "p:ana@x.test", selectedIds: ids }), 'aria-selected="true"')).toBe(1);
  });

  it("marks no folded row for a row click that selected a drawn row", () => {
    const ids = selectionNodeIds(model, { kind: "session", id: "l3" }, true, free);
    expect(count(outline({ selectedId: "s:l3", selectedIds: ids }), "data-agent-outline-holds")).toBe(0);
  });

  it("keeps the pressed row of the panel while a row is selected: one pressed row, always", () => {
    expect(count(panel("c1"), 'aria-pressed="true"')).toBe(1);
    expect(count(panel(null), 'aria-pressed="true"')).toBe(0);
  });

  it("shows the selection of a pick and of a click with one marker, never both", () => {
    const pick = outline({ selectedId: null, selectedIds: lit });
    const click = outline({ selectedId: "s:l3", selectedIds: selectionNodeIds(model, { kind: "session", id: "l3" }, true, free) });
    expect(count(pick, 'aria-selected="true"')).toBe(2);
    expect(count(click, 'aria-selected="true"')).toBe(1);
    expect(rowPicked(rowsFor(OPEN_TREE).find((r) => r.id === "s:l1")!, "s:l3", new Set(["s:l3"]))).toBe(false);
  });

  it("finds the sessions of the machine by the member and the label", () => {
    expect(sessionsOfMachine(model.sessions, free).map((s) => s.id).sort()).toEqual(["l1", "l2"]);
  });
});
