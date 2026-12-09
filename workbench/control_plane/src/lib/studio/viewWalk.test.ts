// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { skippedLine, viewLines, walkViews, WALK_CAP_MS } from "./viewWalk";
import type { WalkDriver, WalkTab } from "./viewWalk";

/** A fake frame: one tablist per group. Opening a tab selects it in its group and may add tabs. */
function fake(spec: {
  views: Record<string, { errors?: string[]; blank?: boolean; findings?: string[]; opens?: string[] }>;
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
    inspect: () => ({ blank: spec.views[current]?.blank === true, findings: spec.views[current]?.findings ?? [] }),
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
    const opened = await walkViews(f.driver, f.now, WALK_CAP_MS);
    expect(opened).toEqual(["B", "C"]);
    expect(f.lines).toEqual([skippedLine(["D", "E"], WALK_CAP_MS)]);
    expect(f.lines[0]).toContain("time cap (10 s)");
    expect(f.lines[0]).toContain("Views not checked: D, E.");
  });

  it("tells the page that it is alive before and after each view", async () => {
    const f = fake({ groups: [["A", "B", "C"]], views: {} });
    let beats = 0;
    f.driver.beat = () => { beats += 1; };
    await walkViews(f.driver, f.now);
    expect(beats).toBe(4);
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
