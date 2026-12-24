// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { junkLine, junkWords, PANEL_STUCK_NOTE, recordName, rootJunk, skippedLine, viewLines, walkViews, WALK_CAP_MS } from "./viewWalk";
import type { WalkDriver, WalkTab } from "./viewWalk";

/** A fake frame: one tablist per group. Opening a tab selects it in its group and may add tabs. */
function fake(spec: {
  views: Record<string, { errors?: string[]; blank?: boolean; findings?: string[]; opens?: string[]; junk?: string[] }>;
  groups: string[][];
  tickMs?: number;
}) {
  let clock = 0;
  const lines: string[] = [];
  const opened: string[] = [];
  const selected = new Map<number, string>();
  const groups = spec.groups.map((g) => [...g]);
  groups.forEach((g, i) => selected.set(i, g[0]));
  let pending: string[] = [];
  let current = groups[0][0];
  const driver: WalkDriver = {
    tabs(): WalkTab[] {
      return groups.flatMap((g, gi) =>
        g.map((name) => ({
          key: `${gi}:${name}`,
          name,
          selected: selected.get(gi) === name,
          open: () => {
            selected.set(gi, name);
            opened.push(name);
            current = name;
            pending = [...(spec.views[name]?.errors ?? [])];
            for (const extra of spec.views[name]?.opens ?? []) {
              if (!groups.some((x) => x.includes(extra))) {
                groups.push([extra, `${extra} 2`]);
                selected.set(groups.length - 1, extra);
              }
            }
          },
        })),
      );
    },
    async settle() {
      clock += spec.tickMs ?? 100;
    },
    takeErrors: () => pending.splice(0, pending.length),
    inspect: () => ({
      blank: spec.views[current]?.blank === true,
      findings: spec.views[current]?.findings ?? [],
      junk: spec.views[current]?.junk ?? [],
    }),
    report: (l) => lines.push(l),
  };
  return { driver, lines, opened, now: () => clock };
}

describe("the view walk of the end-of-build check (task 5761)", () => {
  it("opens each tab of each tablist once, and names the view of an error", async () => {
    const f = fake({
      groups: [["Board", "Table", "Calendar"]],
      views: { Table: { errors: ["Cannot read properties of undefined"] }, Calendar: { blank: true } },
    });
    const opened = await walkViews(f.driver, f.now);
    expect(opened).toEqual(["Table", "Calendar"]);
    expect(f.lines).toEqual([
      'View "Table": Cannot read properties of undefined',
      'View "Calendar" drew nothing. Show a list, a table or an empty state in it.',
    ]);
  });

  it("walks the tabs that a view opens, and reports a layout fault once", async () => {
    const f = fake({
      groups: [["One", "Two"]],
      views: { Two: { opens: ["Inner"], findings: ["Layout: x"] }, Inner: { findings: ["Layout: x"] } },
    });
    const opened = await walkViews(f.driver, f.now);
    expect(opened).toEqual(["Two", "Inner 2"]);
    expect(f.lines.filter((l) => l.includes("Layout: x"))).toEqual(['View "Two": Layout: x']);
  });

  it("stops at the time cap and names the views that it skipped", async () => {
    const f = fake({ groups: [["A", "B", "C", "D", "E"]], views: {}, tickMs: 6_000 });
    const notes: string[] = [];
    f.driver.note = (l) => notes.push(l);
    const opened = await walkViews(f.driver, f.now, WALK_CAP_MS);
    expect(opened).toEqual(["B", "C"]);
    // A note and no error, so a big healthy app passes.
    expect(f.lines).toEqual([]);
    expect(notes).toEqual([skippedLine(["D", "E"], WALK_CAP_MS)]);
    expect(notes[0]).toContain("time cap (8 s)");
    expect(notes[0]).toContain("Views not checked: D, E.");
  });

  it("tells the page that it is alive before and after each view", async () => {
    const f = fake({ groups: [["A", "B", "C"]], views: {} });
    const beats: number[] = [];
    f.driver.beat = (n) => { beats.push(n); };
    await walkViews(f.driver, f.now);
    // Each beat is new: the SDK drops a message that repeats the one before it (`lastConsoleKey` of ccBridge.ts).
    expect(beats).toEqual([1, 2, 3, 4]);
    expect(readFileSync(path.join(__dirname, "screenRuntime.ts"), "utf8")).toContain("runViewWalk((n) => { if (!threw) reportRender(true, `walk ${n}`); })");
  });

  it("reports nothing for a clean screen with one view", async () => {
    const f = fake({ groups: [["Only"]], views: {} });
    expect(await walkViews(f.driver, f.now)).toEqual([]);
    expect(f.lines).toEqual([]);
  });

  it("viewLines skips a finding that an earlier view reported", () => {
    const known = new Set(["a"]);
    expect(viewLines("V", { errors: [], blank: false, findings: ["a", "b"] }, known)).toEqual(['View "V": b']);
  });

  it("skippedLine lists 8 names and counts the rest", () => {
    const line = skippedLine(Array.from({ length: 11 }, (_, i) => `V${i}`), 10_000);
    expect(line).toContain("V7, and 3 more");
  });

  it("the walk reads the same mark that the AppShell draws on each nav item", () => {
    const shell = readFileSync(path.join(__dirname, "kit/app.tsx"), "utf8");
    const walk = readFileSync(path.join(__dirname, "viewWalk.ts"), "utf8");
    expect(shell).toContain("data-cc-view");
    expect(walk).toContain("data-cc-view");
    // A nav click only switches the page: the item is wired to setCurrent and nothing else.
    expect(shell).toContain("onSelect={() => setCurrent(n.id)}");
  });
});

// Task 6605 (round 5 of the Studio build eval): every view of two Mira apps read "No undefined yet.", and the check
// passed them. Mutation: drop the junk lines -> these cases go red.
describe("a view that shows a missing value", () => {
  it("finds undefined, NaN and [object Object] as whole words, each once", () => {
    expect(junkWords("No undefined yet. undefined again. Total NaN. [object Object]")).toEqual(["undefined", "NaN", "[object Object]"]);
    expect(junkWords("Undefined behaviour is not a word here: undefinedness, NaNa")).toEqual([]);
    expect(junkWords("No claims yet.")).toEqual([]);
  });
  it("reads the visible text of the root, and an empty innerText wins over textContent (review of PR 4865)", () => {
    // Mutation: drop the junk of domDriver.inspect -> tsc fails (junk is required); fall back on "" -> a hidden panel counts.
    expect(rootJunk({ innerText: "No undefined yet." })).toEqual(["undefined"]);
    expect(rootJunk({ innerText: "", textContent: "a hidden panel says undefined" })).toEqual([]);
    expect(rootJunk({ textContent: "no innerText here: NaN" })).toEqual(["NaN"]);
    expect(rootJunk(null)).toEqual([]);
  });
  it("fails the first view, with no tab opened, and names it by its selected tab", async () => {
    const f = fake({ groups: [["Only"]], views: { Only: { junk: ["undefined"] } } });
    await walkViews(f.driver, f.now);
    expect(f.lines).toEqual([junkLine(["Only"], "undefined")]);
  });
  it("fails a later view, and names it", async () => {
    const f = fake({ groups: [["Queue", "Board"]], views: { Board: { junk: ["NaN"] } } });
    await walkViews(f.driver, f.now);
    expect(f.lines).toEqual([junkLine(["Board"], "NaN")]);
  });
  it("writes one line for a word, with every view that shows it (mutation: keep the first view only -> a round per view)", async () => {
    const f = fake({ groups: [["A", "B", "C"]], views: { A: { junk: ["undefined"] }, C: { junk: ["undefined"] } } });
    await walkViews(f.driver, f.now);
    expect(f.lines).toEqual([junkLine(["A", "C"], "undefined")]);
  });
  it("names both causes, a wrong prop or key and the text of a sample row", () => {
    expect(junkLine(["Queue"], "undefined")).toContain('A view shows "undefined"');
    expect(junkLine(["Queue"], "undefined")).toContain('View: "Queue".');
    expect(junkLine(["Queue", "Board"], "NaN")).toContain('Views: "Queue", "Board".');
    expect(junkLine(["Queue"], "undefined")).toContain("change the sample row");
  });
  it("keeps the word and both causes inside the 300 characters that the check keeps (review of PR 4865)", () => {
    // Mutation: list every view before the causes -> the cut drops "change the sample row".
    const views = Array.from({ length: 15 }, (_, i) => `My claims / A long tab name number ${i}`);
    const line = `screens/claims/index.tsx:1:1 runtime error: ${junkLine(views, "undefined")}`;
    expect(line.length).toBeLessThanOrEqual(300);
    expect(line).toContain('"undefined"');
    expect(line).toContain("change the sample row");
    // Two names of 39 characters fill the 90 that the names may take (JUNK_NAMES_CHARS, review of PR 4954).
    expect(line).toContain("and 13 more");
  });
  it("still writes the lines when the walk stops at its time cap", async () => {
    // Mutation: write the junk lines only on the normal end of the loop -> red.
    const f = fake({ groups: [["A", "B", "C", "D"]], views: { B: { junk: ["NaN"] } }, tickMs: WALK_CAP_MS });
    await walkViews(f.driver, f.now);
    expect(f.lines).toContain(junkLine(["B"], "NaN"));
  });
});

// Task 6667 (round 5 of the Studio build eval): purchase-requests passed the check, and in Live every open of a request
// ended on "The screen did not load". The panel draws only after a click, and the walk opened no record. Mutation: drop
// the loop over `offers` in walkViews -> these cases go red.
type Panel = { errors?: string[]; junk?: string[]; tabs?: Record<string, { errors?: string[]; junk?: string[] }>; stuck?: boolean };

/** A fake frame with views that offer records, and one panel that a click opens. `log` holds each step in order. */
function recordFake(spec: { groups: string[][]; offers: Record<string, string[]>; panel?: Panel; tickMs?: number }) {
  let clock = 0;
  const lines: string[] = [];
  const notes: string[] = [];
  const log: string[] = [];
  const selected = new Map<number, string>();
  spec.groups.forEach((g, i) => selected.set(i, g[0]));
  let current = spec.groups[0][0];
  const pending: string[] = [];
  const trace: string[] = [];
  let panel: string | null = null;
  let panelTab = "Details";
  const tabsOfPanel = () => ["Details", ...Object.keys(spec.panel?.tabs ?? {})];
  const driver: WalkDriver = {
    tabs: () => spec.groups.flatMap((g, gi) => g.map((name) => ({
      key: `${gi}:${name}`,
      name,
      selected: selected.get(gi) === name,
      open: () => { selected.set(gi, name); current = name; log.push(`view ${name}`); },
    }))),
    async settle() { clock += spec.tickMs ?? 100; trace.push("s"); },
    beat: () => { trace.push("b"); },
    takeErrors: () => pending.splice(0, pending.length),
    inspect: () => ({ blank: false, findings: [], junk: [] }),
    report: (l) => lines.push(l),
    note: (l) => notes.push(l),
    openers: () => (panel ? [] : (spec.offers[current] ?? []).map((kind) => ({
      kind,
      open: () => { panel = kind; panelTab = "Details"; log.push(`open ${kind} in ${current}`); pending.push(...(spec.panel?.errors ?? [])); },
    }))),
    panelTabs: () => (panel ? tabsOfPanel().map((name) => ({
      key: `panel:${name}`,
      name,
      selected: panelTab === name,
      open: () => { panelTab = name; log.push(`panel ${name}`); pending.push(...(spec.panel?.tabs?.[name]?.errors ?? [])); },
    })) : []),
    panelJunk: () => (panel ? (panelTab === "Details" ? spec.panel?.junk : spec.panel?.tabs?.[panelTab]?.junk) ?? [] : []),
    async closePanel() {
      clock += spec.tickMs ?? 100;
      if (spec.panel?.stuck) return false;
      log.push("close");
      panel = null;
      return true;
    },
  };
  return { driver, lines, notes, log, trace, now: () => clock };
}

const SLOT = "RecordPanel: `activity` holds data, not something to draw.";

describe("the walk opens one record of each kind (task 6667)", () => {
  it("opens a row after the views, from the view that showed it, and names that view in an error", async () => {
    const f = recordFake({ groups: [["Board", "Table", "Calendar"]], offers: { Table: ["row"] }, panel: { errors: [SLOT] } });
    expect(await walkViews(f.driver, f.now)).toEqual(["Table", "Calendar"]);
    // The click runs after the last view, so a click that changes the screen hides no view.
    expect(f.log).toEqual(["view Table", "view Calendar", "view Table", "open row in Table", "close"]);
    expect(f.lines).toEqual([`View "${recordName("Table", "row")}": ${SLOT}`]);
    expect(recordName("Table", "row")).toBe("Table (opened row)");
  });

  it("opens one of each kind, the first view included, and nothing for a screen that offers none", async () => {
    const f = recordFake({ groups: [["Board", "Table"]], offers: { Board: ["card"], Table: ["row", "card"] } });
    await walkViews(f.driver, f.now);
    expect(f.log).toEqual(["view Table", "view Board", "open card in Board", "close", "view Table", "open row in Table", "close"]);
    expect(f.lines).toEqual([]);
    const none = recordFake({ groups: [["Board", "Table"]], offers: {} });
    await walkViews(none.driver, none.now);
    expect(none.log).toEqual(["view Table"]);
  });

  it("opens each tab of the panel, and names the tab in an error and in a junk line", async () => {
    const f = recordFake({
      groups: [["Board"]],
      offers: { Board: ["row"] },
      panel: { tabs: { Activity: { errors: ["Cannot read properties of undefined (reading 'map')"], junk: ["undefined"] } } },
    });
    await walkViews(f.driver, f.now);
    expect(f.log).toEqual(["open row in Board", "panel Activity", "close"]);
    expect(f.lines[0]).toBe(`View "Board (opened row) / Activity": Cannot read properties of undefined (reading 'map')`);
    expect(f.lines[1]).toBe(junkLine(["Board (opened row) / Activity"], "undefined"));
  });

  it("writes a fault that the panel repeats once for the record (corpus run: a slot logs on each render)", async () => {
    const f = recordFake({ groups: [["Board"]], offers: { Board: ["row"] }, panel: { errors: [SLOT, SLOT], tabs: { Activity: { errors: [SLOT, "other"] } } } });
    await walkViews(f.driver, f.now);
    expect(f.lines).toEqual([`View "Board (opened row)": ${SLOT}`, 'View "Board (opened row) / Activity": other']);
  });

  it("beats after each settle of a record, so the check never stores a quiet ok in the middle (review of PR 4954)", async () => {
    const f = recordFake({
      groups: [["Home", "Requests"], ["Open", "Closed"]],
      offers: { Closed: ["row"] },
      panel: { tabs: { Items: {}, Files: {}, Activity: { errors: ["late tab fault"] } } },
    });
    await walkViews(f.driver, f.now);
    expect(f.log.filter((s) => s.startsWith("panel"))).toEqual(["panel Items", "panel Files", "panel Activity"]);
    expect(f.trace.join("")).not.toContain("ss");
  });

  it("keeps the whole name of an opened record in a junk line (review of PR 4954)", () => {
    const name = "Leave balances / Table (opened row) / Activity";
    expect(junkLine([name, "Requests / Board (opened card)"], "undefined")).toContain(`"${name}", "Requests / Board (opened card)"`);
  });

  it("stops opening records when a panel stays open, with a note that does not fail the check", async () => {
    const f = recordFake({ groups: [["Board", "Table"]], offers: { Board: ["card"], Table: ["row"] }, panel: { stuck: true } });
    await walkViews(f.driver, f.now);
    expect(f.log.filter((s) => s.startsWith("open"))).toEqual(["open card in Board"]);
    expect(f.notes).toEqual([PANEL_STUCK_NOTE]);
    expect(f.lines).toEqual([]);
  });

  it("keeps time for one record: the views stop early and the record still opens", async () => {
    const views = Array.from({ length: 12 }, (_, i) => `V${i}`);
    const f = recordFake({ groups: [views], offers: { V0: ["row"] }, tickMs: 1_000 });
    const opened = await walkViews(f.driver, f.now);
    expect(opened.length).toBeLessThan(views.length - 1);
    expect(f.notes[0]).toMatch(/^The view check stopped at its time cap/);
    expect(f.log).toContain("open row in V0");
  });

  it("notes a record that the cap left unopened", async () => {
    const f = recordFake({ groups: [["A", "B"]], offers: { A: ["row"], B: ["card"] }, tickMs: 3_000 });
    await walkViews(f.driver, f.now, WALK_CAP_MS);
    expect(f.log.filter((s) => s.startsWith("open"))).toEqual(["open row in A"]);
    expect(f.notes).toContain("The view check stopped at its time cap before it opened a card.");
  });

  it("the kit marks the parts that the walk opens", () => {
    const walk = readFileSync(path.join(__dirname, "viewWalk.ts"), "utf8");
    const table = readFileSync(path.join(__dirname, "kit/dataTable.tsx"), "utf8");
    const board = readFileSync(path.join(__dirname, "kit/kanban.tsx"), "utf8");
    expect(walk).toContain("[data-cc-open]");
    expect(table).toContain('data-cc-open={onRowClick ? "row" : undefined}');
    expect(board).toContain('data-cc-open={onItemClick ? "card" : undefined}');
  });
});
