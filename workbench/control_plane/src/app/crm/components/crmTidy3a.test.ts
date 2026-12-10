// CRM tidy 3a (task 6057): the board draws Won and Lost apart, and the setup
// check proposes. One block for each rule. Each rule has a test that fails when
// the rule breaks.

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { orderStageList, toLeadLanes } from "../lib/board";
import { DEFAULT_SHAPE, groupsClosed, readBoardShape, splitClosed } from "../lib/boardShape";
import { CLOSED_CHOICE, laneChoices, shownChoice } from "../lib/phoneLane";
import {
  allProposals,
  doneLine,
  idsToCount,
  likeness,
  MAX_PROPOSALS,
  proposalsFor,
  readLater,
  saysLost,
  TIDY_LATER_MS,
  wordsOf,
  writeLater,
} from "../lib/stageCheck";
import { tidySpec } from "../lib/stageCheckSaves";
import type { Status } from "../lib/types";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf-8");

const stage = (id: string, name: string, type: Status["type"], position: number, more: Partial<Status> = {}): Status =>
  ({ id, name, type, position, color: "gray", is_default: false, probability: 20, ...more }) as Status;

// The Fracktal shape: a Lost stage first, an open "Rejected", Won in the middle.
const LEADS = [
  stage("re", "Re-Evaluate", "lost", 10),
  stage("new", "New Lead", "open", 20),
  stage("rej", "Rejected", "open", 30),
  stage("won", "Qualified", "won", 40),
];

describe("1 · the board draws open stages in order, then Won and Lost apart", () => {
  it("is on by default, and the option keeps the saved order", () => {
    expect(DEFAULT_SHAPE.keepOrder).toBe(false);
    expect(groupsClosed(DEFAULT_SHAPE)).toBe(true);
    expect(groupsClosed({ keepOrder: true })).toBe(false);
    // A board with no shape control, such as a test, keeps the order.
    expect(groupsClosed(null)).toBe(false);
  });

  it("splits Won, then Lost, after the open stages, in the order they stand", () => {
    const lanes = LEADS.map((status) => ({ status, count: 1 }));
    const { open, closed } = splitClosed(lanes);
    expect(open.map((l) => l.status.id)).toEqual(["new", "rej"]);
    expect(closed.map((l) => l.status.id)).toEqual(["won", "re"]);
  });

  it("reads the old option as nothing, and the new one as it was saved", () => {
    const store = {
      getItem: () => '{"mergeClosed":true,"keepOrder":true}',
      setItem: () => {},
    };
    expect(readBoardShape("a@x.io|o", "leads", store).keepOrder).toBe(true);
    const old = { getItem: () => '{"mergeClosed":false}', setItem: () => {} };
    expect(readBoardShape("a@x.io|o", "leads", old)).toEqual(DEFAULT_SHAPE);
  });

  it("changes the board only: the lists, the stage menu and the settings keep the saved order", () => {
    expect(orderStageList("leads", LEADS, "native").map((s) => s.id)).toEqual(["re", "new", "rej", "won"]);
    expect(orderStageList("deals", LEADS, "native").map((s) => s.id)).toEqual(["re", "new", "rej", "won"]);
    const lanes = toLeadLanes(LEADS, {});
    expect(lanes.map((l) => l.status.id)).toEqual(["re", "new", "rej", "won"]);
    // The split lives in the board component, and in no list or report.
    const board = read("./KanbanBoard.tsx");
    expect(board).toContain("groupsClosed(shape?.shape) ? splitClosed(all)");
    for (const file of ["../lib/board.ts", "../lib/settings.ts", "./RecordList.tsx", "./Reports.tsx", "./PipelineSettings.tsx"]) {
      expect(read(file), file).not.toContain("splitClosed");
    }
  });

  it("opens the phone on the first open stage, and lists the open stages first", () => {
    const lanes = LEADS.map((status) => ({ status, count: 1 }));
    const { open, closed } = splitClosed(lanes);
    const choices = laneChoices(open, closed, "Won and lost");
    expect(choices.map((c) => c.id)).toEqual(["new", "rej", CLOSED_CHOICE]);
    expect(shownChoice(null, choices)).toBe("new");
  });

  it("draws the lane for the leads board and the deals board, and a company module board draws none", () => {
    const board = read("./KanbanBoard.tsx");
    expect(board).not.toContain("isDeals && shape?.shape");
    const modules = read("./ModuleList.tsx");
    expect(modules).not.toContain("KanbanBoard");
    expect(modules).not.toContain("groupsClosed");
    // The narrow lane is opt in: no other board passes `quiet`.
    expect(read("../../../components/board/BoardColumn.tsx")).toContain("quiet = false");
    expect(board).toContain("quiet={!phone}");
  });

  it("offers the option in Board options for both boards", () => {
    const bar = read("./CrmViewBar.tsx");
    expect(bar).toContain("Keep Won and Lost in the saved order");
    expect(bar).not.toContain('shape?.entity === "deals" ? (\n                <Button\n                  variant="ghost"\n                  size="sm"\n                  className="w-full justify-start"\n                  icon="Archive"');
  });
});

describe("2 · the setup check proposes and never writes", () => {
  it("proposes to mark a lost-sounding stage as Lost, once", () => {
    expect(saysLost({ name: "Rejected", type: "open" })).toBe(true);
    expect(saysLost({ name: "Junk Lead", type: "open" })).toBe(true);
    expect(saysLost({ name: "Not Interested", type: "open" })).toBe(true);
    expect(saysLost({ name: "Lost to competitor", type: "open" })).toBe(true);
    expect(saysLost({ name: "Rejected", type: "lost" })).toBe(false);
    expect(saysLost({ name: "Qualified", type: "open" })).toBe(false);
    const list = proposalsFor("lead", LEADS);
    expect(list.filter((t) => t.kind === "lost").map((t) => t.id)).toEqual(["lost:lead:rej"]);
  });

  it("says the numbers and what Lost does, true to the code", () => {
    const [lost] = proposalsFor("lead", LEADS);
    const words = wordsOf(lost, { rej: 602 });
    expect(words.title).toBe("Rejected holds 602 leads and is not marked Lost. Mark it as Lost?");
    // No figure of a lead reads the type of its status, so the copy claims no count change.
    expect(words.effect).toContain("No lead moves and no count changes");
    const deal = proposalsFor("deal", [stage("d", "Lost deals", "open", 10), stage("o", "New", "open", 20)])[0];
    expect(wordsOf(deal, { d: 3 }).effect).toContain("Its 3 deals leave the open pipeline and the forecast");
    // With no count read, the line invents none.
    expect(wordsOf(lost, {}).title).toBe("Rejected is not marked Lost. Mark it as Lost?");
  });

  it("finds two stages that look the same, and says Rename one, with no merge", () => {
    expect(likeness("New Lead")).toBe(likeness("New Leads"));
    expect(likeness("Won")).not.toBe(likeness("Lost"));
    const list = proposalsFor("lead", [stage("a", "New Lead", "open", 10), stage("b", "New Leads", "open", 20)]);
    const alike = list.find((t) => t.kind === "alike");
    expect(alike).toBeTruthy();
    const words = wordsOf(alike!, { a: 4, b: 9 });
    expect(words.title).toContain("look the same");
    expect(words.title).toContain("New Lead holds 4 and New Leads holds 9");
    expect(words.action).toMatch(/^Rename /);
    expect(words.effect).toContain("Nothing here moves records");
    expect(idsToCount([alike!]).sort()).toEqual(["a", "b"]);
  });

  it("finds a Won or Lost stage before an open stage, and plans the new positions", () => {
    const order = proposalsFor("lead", LEADS).find((t) => t.kind === "order");
    expect(order && order.kind === "order" ? order.closed.map((s) => s.id) : []).toEqual(["re"]);
    if (order?.kind !== "order") throw new Error("no order proposal");
    // new, rej, won, re → 10, 20, 30, 40
    expect(order.patches).toEqual([
      { id: "new", from: 20, to: 10 },
      { id: "rej", from: 30, to: 20 },
      { id: "won", from: 40, to: 30 },
      { id: "re", from: 10, to: 40 },
    ]);
    // A list that reads (two pipelines) gets no order proposal, and a tidy list none.
    expect(proposalsFor("lead", LEADS, { several: true }).some((t) => t.kind === "order")).toBe(false);
    expect(proposalsFor("lead", [stage("a", "A", "open", 10), stage("w", "W", "won", 20)])).toEqual([]);
  });

  it("shows at most five, lost first", () => {
    const many = Array.from({ length: 8 }, (_, i) => stage(`s${i}`, `Rejected ${i}`, "open", (i + 1) * 10));
    const all = allProposals({ deal: [], lead: many });
    expect(all).toHaveLength(8);
    expect(MAX_PROPOSALS).toBe(5);
    const card = read("./StageTidyCard.tsx");
    expect(card).toContain("open.slice(0, MAX_PROPOSALS)");
  });

  it("keeps a postponed proposal away for a week", () => {
    const m: Record<string, string> = {};
    const store = { getItem: (k: string) => m[k] ?? null, setItem: (k: string, v: string) => void (m[k] = v) };
    expect(TIDY_LATER_MS).toBe(7 * 24 * 60 * 60 * 1000);
    writeLater("a@x.io|o", "lost:lead:rej", 1_000, store);
    expect([...readLater("a@x.io|o", 2_000, store)]).toEqual(["lost:lead:rej"]);
    expect(readLater("a@x.io|o", 1_000 + TIDY_LATER_MS + 1, store).size).toBe(0);
    expect(readLater("b@x.io|o", 2_000, store).size).toBe(0);
    expect(readLater(null, 2_000, store).size).toBe(0);
  });

  it("writes nothing on open: the card reads counts and the buttons write", () => {
    const card = read("./StageTidyCard.tsx");
    // The only call to the api outside a button is a read of a page of records.
    expect((card.match(/\bapi\s*\.\s*\w+/g) ?? []).map((m) => m.replace(/\s+/g, ""))).toEqual(["api.listRecords"]);
    for (const verb of ["patchStatus", "createStatus", "deleteStatus", "orderStatuses"]) {
      expect(card, verb).not.toContain(verb);
    }
    expect(card).toContain("onClick={() => void apply()}");
  });

  it("is for an admin of a Native CRM only, in the settings page", () => {
    const settings = read("./PipelineSettings.tsx");
    const at = settings.indexOf("<StageTidyCard");
    expect(at).toBeGreaterThan(0);
    expect(settings.slice(at - 200, at)).toContain("showAdminCards &&");
    // The Mirror branches end before the Native branch begins.
    const native = settings.indexOf("      ) : (\n        <>\n          {showAdminCards && (show(\"stages\")");
    expect(native).toBeGreaterThan(0);
    expect(at).toBeGreaterThan(native);
  });

  it("marks Lost with the type and the win chance together, and Undo puts both back", async () => {
    const calls: Array<[string, string, Record<string, unknown>]> = [];
    const send = {
      patchStatus: async (kind: string, id: string, body: Record<string, unknown>) => {
        calls.push([kind, id, body]);
      },
    };
    const [tidy] = proposalsFor("lead", LEADS);
    if (tidy.kind !== "lost") throw new Error("no lost proposal");
    const spec = tidySpec({ tidy, write: (work) => work().then(() => undefined), send: send as never });
    await spec.write();
    expect(calls).toEqual([["lead", "rej", { type: "lost", probability: 0 }]]);
    const undo = typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo;
    await undo!.undo();
    expect(calls[1]).toEqual(["lead", "rej", { type: "open", probability: 20 }]);
    expect(doneLine(tidy)).toBe("Rejected is now marked Lost.");
  });

  it("moves the closed stages with one logged write for each, and Undo puts the positions back", async () => {
    const calls: Array<[string, Record<string, unknown>]> = [];
    const send = {
      patchStatus: async (_kind: string, id: string, body: Record<string, unknown>) => void calls.push([id, body]),
    };
    const tidy = proposalsFor("lead", LEADS).find((t) => t.kind === "order")!;
    if (tidy.kind !== "order") throw new Error("no order proposal");
    const spec = tidySpec({ tidy, write: (work) => work().then(() => undefined), send: send as never });
    await spec.write();
    expect(calls.map(([id, b]) => [id, b.position])).toEqual([["new", 10], ["rej", 20], ["won", 30], ["re", 40]]);
    calls.length = 0;
    const undo = typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo;
    await undo!.undo();
    expect(calls.map(([id, b]) => [id, b.position])).toEqual([["new", 20], ["rej", 30], ["won", 40], ["re", 10]]);
  });
});
