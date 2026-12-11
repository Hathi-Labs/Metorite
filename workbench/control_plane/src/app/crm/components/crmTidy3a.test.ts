// CRM tidy 3a (task 6057): the board draws Won and Lost apart, and the setup
// check proposes. One block for each rule. Each rule has a test that fails when
// the rule breaks.

import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BoardColumn } from "@/components/board/BoardColumn";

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
  canMarkLost,
  isDone,
  wordsOf,
  writeLater,
} from "../lib/stageCheck";
import { renameStageSpec, TIDY_CHANGED, tidySpec } from "../lib/stageCheckSaves";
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
  it("is off by default (D137), and the option turns it on", () => {
    expect(DEFAULT_SHAPE.closedAtEnd).toBe(false);
    expect(groupsClosed(DEFAULT_SHAPE)).toBe(false);
    expect(groupsClosed({ closedAtEnd: true })).toBe(true);
    expect(groupsClosed(null)).toBe(false);
  });

  it("draws a lane exactly as main does when the option is off", () => {
    const html = renderToStaticMarkup(createElement(BoardColumn, { header: { title: "New", count: 1, accent: "gray" } as never }));
    expect(html).toContain(
      'class="tech-transition relative flex shrink-0 flex-col rounded-lg border border-border bg-muted/30 w-72 p-2 "',
    );
    const phone = renderToStaticMarkup(createElement(BoardColumn, { header: null, fullWidth: true }));
    expect(phone).toContain("border border-border bg-muted/30 w-full p-2 ");
    // The quiet look is opt in, and the closed lane keeps it under the refresh look.
    const board = read("./KanbanBoard.tsx");
    const closedLane = board.slice(board.indexOf("quiet={!phone}"), board.indexOf("{closed.map("));
    expect(closedLane).toContain('data-quiet-lane=""');
    const css = read("../../../app/globals.css");
    expect(css).toMatch(/\[data-rf-crm-lane\]\[data-quiet-lane\] \{[^}]*border-style: dashed/);
  });

  it("splits Won, then Lost, after the open stages, in the order they stand", () => {
    const lanes = LEADS.map((status) => ({ status, count: 1 }));
    const { open, closed } = splitClosed(lanes);
    expect(open.map((l) => l.status.id)).toEqual(["new", "rej"]);
    expect(closed.map((l) => l.status.id)).toEqual(["won", "re"]);
  });

  it("reads the old merge option as the new one, and a bad value as off", () => {
    const old = { getItem: () => '{"mergeClosed":true}', setItem: () => {} };
    expect(readBoardShape("a@x.io|o", "deals", old).closedAtEnd).toBe(true);
    const saved = { getItem: () => '{"closedAtEnd":true}', setItem: () => {} };
    expect(readBoardShape("a@x.io|o", "leads", saved).closedAtEnd).toBe(true);
    const bad = { getItem: () => '{"closedAtEnd":"yes"}', setItem: () => {} };
    expect(readBoardShape("a@x.io|o", "leads", bad)).toEqual(DEFAULT_SHAPE);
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
    expect(bar).toContain("Won and Lost at the end");
    expect(bar).toContain("shape.change({ closedAtEnd: !shape.shape.closedAtEnd })");
  });

  it("moves a lead from the record page through the board's path, which asks for a lost reason", () => {
    const page = read("../page.tsx");
    const menu = page.slice(page.indexOf("onMoveStatus={"), page.indexOf("onLog={"));
    expect(menu).toMatch(/entity === "leads"[^]*?void moveCard\(\s*"leads"/);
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
    expect(list.filter((t) => t.kind === "lost").map((t) => t.id)).toEqual(["lost:lead:rej:Rejected:open"]);
  });

  it("says the numbers and what Lost does, true to the code", () => {
    const [lost] = proposalsFor("lead", LEADS);
    const words = wordsOf(lost, { rej: 602 });
    expect(words.title).toBe("Rejected holds 602 leads and is not marked Lost. Mark it as Lost?");
    // No figure of a lead reads the type of its status, so the copy claims no count change.
    expect(words.effect).toContain("No lead moves and no count changes");
    expect(words.effect).toContain("A move into it then asks for a lost reason.");
    const deal = proposalsFor("deal", [stage("d", "Lost deals", "open", 10, { probability: 0 }), stage("o", "New", "open", 20), stage("x", "Closed Lost", "lost", 30)])[0];
    expect(wordsOf(deal, { d: 3 }).effect).toContain("Its 3 deals leave the open pipeline and the forecast");
    expect(wordsOf(deal, { d: 3 }).effect).toContain("asks for a lost reason");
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

  it("keeps a postponed proposal away until a fact changes, with no timeout", () => {
    const m: Record<string, string> = {};
    const store = { getItem: (k: string) => m[k] ?? null, setItem: (k: string, v: string) => void (m[k] = v) };
    writeLater("a@x.io|o", "lost:lead:rej:Rejected:open", store);
    expect([...readLater("a@x.io|o", store)]).toEqual(["lost:lead:rej:Rejected:open"]);
    expect(readLater("b@x.io|o", store).size).toBe(0);
    expect(readLater(null, store).size).toBe(0);
    // The id holds the name and the type, so a changed fact is a new proposal.
    const renamed = LEADS.map((x) => (x.id === "rej" ? { ...x, name: "Rejected now" } : x));
    const ids = (list: Status[]) => proposalsFor("lead", list).filter((t) => t.kind === "lost").map((t) => t.id);
    expect(ids(renamed)).not.toEqual(ids(LEADS));
    expect(read("../lib/stageCheck.ts")).not.toMatch(/Date\.now|TIDY_LATER_MS/);
  });

  it("offers Mark Lost on a deal stage only when its Undo is safe", () => {
    const base = [stage("d", "Rejected", "open", 10, { probability: 0 }), stage("o", "New", "open", 20)];
    const lostA = stage("l", "Closed Lost", "lost", 30);
    // No other visible Lost stage: Undo would hit the route's 422.
    expect(proposalsFor("deal", base).some((t) => t.kind === "lost")).toBe(false);
    expect(proposalsFor("deal", [...base, { ...lostA, hidden: true }]).some((t) => t.kind === "lost")).toBe(false);
    expect(proposalsFor("deal", [...base, lostA]).some((t) => t.kind === "lost")).toBe(true);
    // A win chance above 0 would be written to each pipeline: no proposal.
    expect(canMarkLost("deal", stage("d", "Rejected", "open", 10, { probability: 20 }), [lostA])).toBe(false);
    // A lead status has no pipelines of win chance, so it needs neither.
    expect(canMarkLost("lead", LEADS[2], LEADS)).toBe(true);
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

  /** A fake route: it keeps the stages, and counts each write. */
  const fake = (start: Status[], failFrom = -1) => {
    let failAt = failFrom;
    const rows = start.map((r) => ({ ...r }));
    const calls: Array<[string, Record<string, unknown>]> = [];
    return {
      rows,
      calls,
      send: {
        patchStatus: async (_k: string, id: string, body: Record<string, unknown>) => {
          if (calls.length === failAt) {
            failAt = -1;
            throw new Error("refused");
          }
          calls.push([id, body]);
          Object.assign(rows.find((r) => r.id === id)!, body);
        },
        listStatuses: async () => rows.map((r) => ({ ...r })),
      } as never,
    };
  };
  const now = (work: () => Promise<unknown>) => work().then(() => undefined);
  const undoOf = (spec: ReturnType<typeof tidySpec>) => (typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo)!;

  it("marks a lead status Lost with the type and the win chance, and Undo puts both back", async () => {
    const f = fake(LEADS);
    const [tidy] = proposalsFor("lead", LEADS);
    if (tidy.kind !== "lost") throw new Error("no lost proposal");
    const spec = tidySpec({ tidy, write: now, send: f.send });
    await spec.write();
    expect(f.calls).toEqual([["rej", { type: "lost", probability: 0 }]]);
    await undoOf(spec).undo();
    expect(f.calls[1]).toEqual(["rej", { type: "open", probability: 20 }]);
    expect(doneLine(tidy)).toBe("Rejected is now marked Lost.");
  });

  it("marks a deal stage Lost with the type only, so no pipeline's win chance is written", async () => {
    const deals = [stage("d", "Rejected", "open", 10, { probability: 0 }), stage("o", "New", "open", 20), stage("l", "Closed Lost", "lost", 30)];
    const f = fake(deals);
    const tidy = proposalsFor("deal", deals).find((t) => t.kind === "lost")!;
    if (tidy.kind !== "lost") throw new Error("no lost proposal");
    const spec = tidySpec({ tidy, write: now, send: f.send });
    await spec.write();
    await undoOf(spec).undo();
    expect(f.calls).toEqual([["d", { type: "lost" }], ["d", { type: "open" }]]);
    for (const [, body] of f.calls) expect(body).not.toHaveProperty("probability");
  });

  it("does not undo over a later edit, and says so", async () => {
    const f = fake(LEADS);
    const [tidy] = proposalsFor("lead", LEADS);
    if (tidy.kind !== "lost") throw new Error("no lost proposal");
    const spec = tidySpec({ tidy, write: now, send: f.send });
    await spec.write();
    // Someone else sets the status to "ongoing" in the meantime.
    f.rows.find((r) => r.id === "rej")!.type = "ongoing";
    f.calls.length = 0;
    await expect(undoOf(spec).undo()).rejects.toThrow(TIDY_CHANGED);
    expect(f.calls).toEqual([]);
    // The rename Undo reads the name first too.
    const rf = fake(LEADS);
    const rename = renameStageSpec({ kind: "lead", id: "new", before: "New Lead", after: "Fresh", write: now, send: rf.send });
    await rename.write();
    rf.rows.find((r) => r.id === "new")!.name = "Someone's name";
    await expect((typeof rename.undo === "function" ? rename.undo(undefined) : rename.undo)!.undo()).rejects.toThrow(TIDY_CHANGED);
  });

  it("moves the closed stages with one logged write for each, and Undo puts the positions back", async () => {
    const f = fake(LEADS);
    const tidy = proposalsFor("lead", LEADS).find((t) => t.kind === "order")!;
    if (tidy.kind !== "order") throw new Error("no order proposal");
    const spec = tidySpec({ tidy, write: now, send: f.send });
    await spec.write();
    expect(f.calls.map(([id, b]) => [id, b.position])).toEqual([["new", 10], ["rej", 20], ["won", 30], ["re", 40]]);
    f.calls.length = 0;
    await undoOf(spec).undo();
    expect(f.calls.map(([id, b]) => [id, b.position])).toEqual([["new", 20], ["rej", 30], ["won", 40], ["re", 10]]);
  });

  it("leaves nothing half written when the third move fails", async () => {
    const f = fake(LEADS, 2);
    const tidy = proposalsFor("lead", LEADS).find((t) => t.kind === "order")!;
    if (tidy.kind !== "order") throw new Error("no order proposal");
    const spec = tidySpec({ tidy, write: now, send: f.send });
    await expect(spec.write()).rejects.toThrow("refused");
    expect(f.rows.map((r) => [r.id, r.position])).toEqual(LEADS.map((r) => [r.id, r.position]));
  });

  it("says done only when the stage on screen shows the write", () => {
    const [lost] = proposalsFor("lead", LEADS);
    expect(isDone(lost, [], LEADS)).toBe(false);
    expect(isDone(lost, [], LEADS.map((x) => (x.id === "rej" ? { ...x, type: "lost" as const } : x)))).toBe(true);
    // The row draws the done line from this fact, and not from the absence of a proposal.
    const card = read("./StageTidyCard.tsx");
    expect(card).toContain("isDone(tidy, dealStatuses, leadStatuses)");
    expect(card).toContain("const resolved = !inOpen && done;");
  });
});
