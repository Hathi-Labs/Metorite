/**
 * WS-64 OP-12 (D-OP-17): the fold rule of the view tab row. The runner has no
 * layout, so the arithmetic is tested here and the look is a capture.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { VIEW_MODES } from "./commands";
import {
  ADD_WIDTH,
  BACKLOG_CANVAS,
  ICON_ACTION,
  ICON_ONLY_BELOW,
  type TabSpec,
  backlogOffered,
  canvasOnScreen,
  canvasTitle,
  canvasesFor,
  foldTabs,
  layoutTabs,
  stylePickerOffered,
  tabWidth,
  viewTabIcon,
} from "./viewTabs";

const label = (id: string) => id.charAt(0).toUpperCase() + id.slice(1);
/** The seven canvases of a Flow node: every canvas but the Backlog (SP-3a). */
const CANVASES: TabSpec[] = canvasesFor(VIEW_MODES, false).map((m) => ({
  id: m.id,
  label: label(m.id),
  kind: "canvas",
}));
const views = (n: number): TabSpec[] =>
  Array.from({ length: n }, (_, i) => ({ id: `v${i}`, label: `Saved view ${i}`, kind: "view" as const }));

describe("view tab row", () => {
  it("draws every tab when the row is wide", () => {
    const tabs = [...CANVASES, ...views(2)];
    const out = layoutTabs({ tabs, active: ["board"], available: 1100, viewport: 1440 });
    expect(out.iconOnly).toBe(false);
    expect(out.folded).toEqual([]);
    expect(out.visible).toEqual(tabs.map((t) => t.id));
  });

  it("shows icons only below 1280 px of window", () => {
    const tabs = [...CANVASES, ...views(1)];
    expect(layoutTabs({ tabs, active: ["list"], available: 1100, viewport: ICON_ONLY_BELOW - 1 }).iconOnly).toBe(true);
    expect(layoutTabs({ tabs, active: ["list"], available: 1100, viewport: ICON_ONLY_BELOW }).iconOnly).toBe(false);
  });

  it("drops the labels before it folds a tab", () => {
    const wide = foldTabs({ tabs: CANVASES, active: ["list"], available: 10_000, iconOnly: false });
    expect(wide.folded).toEqual([]);
    // Too narrow for seven labels, wide enough for seven icons and "+ View".
    const narrow = layoutTabs({
      tabs: CANVASES,
      active: ["list"],
      available: CANVASES.length * 30 + (CANVASES.length - 1) * 4 + 4 + ADD_WIDTH + 4,
      viewport: 1440,
    });
    expect(narrow.iconOnly).toBe(true);
    expect(narrow.folded).toEqual([]);
  });

  it("folds the extra tabs into More, in order, and loses none", () => {
    const tabs = [...CANVASES, ...views(8)];
    const out = layoutTabs({ tabs, active: ["board"], available: 700, viewport: 1024 });
    expect(out.iconOnly).toBe(true);
    expect(out.folded.length).toBeGreaterThan(0);
    expect(out.visible.slice(0, CANVASES.length)).toEqual(CANVASES.map((c) => c.id));
    expect([...out.visible, ...out.folded].sort()).toEqual(tabs.map((t) => t.id).sort());
    expect(out.folded).toEqual(tabs.map((t) => t.id).filter((id) => out.folded.includes(id)));
  });

  it("keeps all canvases while any saved view shows", () => {
    const tabs = [...CANVASES, ...views(8)];
    for (const available of [400, 450, 520, 600, 700, 900, 1100]) {
      const out = layoutTabs({ tabs, active: ["board"], available, viewport: 1024 });
      const canvasesKept = CANVASES.every((c) => out.visible.includes(c.id));
      const viewShown = out.visible.some((id) => id.startsWith("v"));
      if (viewShown) expect(canvasesKept, `width ${available}`).toBe(true);
    }
  });

  it("folds the saved views first, last first", () => {
    const tabs = [...CANVASES, ...views(8)];
    const out = layoutTabs({ tabs, active: ["board"], available: 560, viewport: 1024 });
    expect(out.visible.slice(0, CANVASES.length)).toEqual(CANVASES.map((c) => c.id));
    expect(out.folded.length).toBeGreaterThan(0);
    expect(out.folded.every((id) => id.startsWith("v"))).toBe(true);
    // The first views stay, the last ones go.
    expect(out.folded).toEqual(tabs.map((t) => t.id).filter((id) => out.folded.includes(id)));
    expect(out.visible).toContain("v0");
    expect(out.folded).toContain("v7");
  });

  it("keeps the saved view on screen ahead of the others", () => {
    const tabs = [...CANVASES, ...views(8)];
    const out = layoutTabs({ tabs, active: ["board", "v7"], available: 560, viewport: 1024 });
    expect(out.visible).toContain("v7");
  });

  it("folds canvases only when even the seven icons do not fit", () => {
    const tabs = [...CANVASES, ...views(2)];
    // Seven icons, six gaps, the margin, "+ View" and "More": the least that holds all seven.
    const least = CANVASES.length * 30 + (CANVASES.length - 1) * 4 + 4 + ICON_ACTION + ICON_ACTION + 4;
    const fits = layoutTabs({ tabs, active: ["board"], available: least, viewport: 1024 });
    expect(CANVASES.every((c) => fits.visible.includes(c.id))).toBe(true);
    expect(fits.folded.every((id) => id.startsWith("v"))).toBe(true);
    const tight = layoutTabs({ tabs, active: ["table"], available: least - 40, viewport: 1024 });
    expect(tight.folded.some((id) => CANVASES.some((c) => c.id === id))).toBe(true);
    expect(tight.visible).toContain("table");
    expect(tight.folded).toContain("v0");
  });

  it("keeps the canvas on screen when nothing else fits", () => {
    const out = foldTabs({ tabs: [...CANVASES, ...views(3)], active: ["table"], available: 10, iconOnly: true });
    expect(out.visible).toEqual(["table"]);
  });

  it("selects no tab for the lens (null)", () => {
    const out = foldTabs({ tabs: CANVASES, active: [null], available: 10_000, iconOnly: false });
    expect(out.folded).toEqual([]);
  });

  it("is data-driven: one more canvas is one more entry", () => {
    const seven = [...CANVASES, { id: "backlog", label: "Backlog", kind: "canvas" as const }];
    const out = layoutTabs({ tabs: seven, active: ["board"], available: 10_000, viewport: 1440 });
    expect(out.visible).toContain("backlog");
  });

  it("sizes a tab by its label, and caps a saved view name", () => {
    const long: TabSpec = { id: "x", label: "A very long saved view name indeed", kind: "view" };
    expect(tabWidth(CANVASES[0], true)).toBeLessThan(tabWidth(CANVASES[0], false));
    expect(tabWidth(long, true)).toBe(tabWidth(long, false));
    expect(tabWidth(long, false)).toBeLessThanOrEqual(176);
  });

  it("names the key in a tooltip, and the canvas of a view in its icon", () => {
    expect(canvasTitle("Board", "b")).toBe("Board (b)");
    expect(canvasTitle("Board", undefined)).toBe("Board");
    expect(viewTabIcon("board")).toBe("Kanban");
    expect(viewTabIcon("list")).toBe("List");
    expect(VIEW_MODES.map((m) => m.key)).toEqual(["o", "p", "b", "l", "t", "c", "m", "k", "a"]);
  });
});

// ── WS-39 SP-3a: which canvases a node offers ───────────────────────────────

describe("the Backlog canvas in the tab row", () => {
  const ids = (backlog: boolean) => canvasesFor(VIEW_MODES, backlog).map((m) => m.id);

  it("shows only on a Sprints node in an org that the flag holds", () => {
    expect(backlogOffered("sprints", true)).toBe(true);
    // The flag is off: the cycle list answered 404.
    expect(backlogOffered("sprints", false)).toBe(false);
    // Nobody knows yet: the tab waits, so a dark org never sees it flash.
    expect(backlogOffered("sprints", null)).toBe(false);
    // Any other style never shows it, whatever the flag says.
    for (const style of ["flow", "shape_up", "plan", "personal", ""]) {
      expect(backlogOffered(style, true), style).toBe(false);
    }
  });

  it("is one more canvas for a Sprints node, and none for any other node", () => {
    expect(ids(false)).toEqual(["overview", "board", "list", "table", "calendar", "timeline", "agents"]);
    // The Backlog sits after the Timeline. The Agents map stays last (SW-112).
    expect(ids(true)).toEqual(["overview", "board", "list", "table", "calendar", "timeline", BACKLOG_CANVAS, "agents"]);
    expect(ids(false)).not.toContain(BACKLOG_CANVAS);
  });

  it("folds like any other canvas when the node offers it", () => {
    const eight = canvasesFor(VIEW_MODES, true).map((m) => ({
      id: m.id,
      label: label(m.id),
      kind: "canvas" as const,
    }));
    const out = layoutTabs({ tabs: [...eight, ...views(2)], active: ["backlog"], available: 10_000, viewport: 1440 });
    expect(out.visible).toContain(BACKLOG_CANVAS);
    const narrow = foldTabs({ tabs: eight, active: [BACKLOG_CANVAS], available: 10, iconOnly: true });
    expect(narrow.visible).toEqual([BACKLOG_CANVAS]);
  });

  it("falls back to the default canvas when the node does not offer the pick", () => {
    expect(canvasOnScreen("backlog", ids(true), "board")).toBe("backlog");
    // The Backlog of a Sprints project does not follow the member to a Flow one.
    expect(canvasOnScreen("backlog", ids(false), "board")).toBe("board");
    expect(canvasOnScreen(null, ids(true), "list")).toBe("list");
    expect(canvasOnScreen("table", ids(false), "board")).toBe("table");
  });
});

// ── WS-39 SP-3a: the picker follows the flag (review of PR 2812) ────────────

describe("How this team works", () => {
  it("shows only while the probe says that the flag holds the org", () => {
    expect(stylePickerOffered(true)).toBe(true);
    // The cycle list answered 404: the flag is off, and the Backlog stays dark.
    expect(stylePickerOffered(false)).toBe(false);
    // Nobody knows yet: the picker waits, so a dark org never sees it.
    expect(stylePickerOffered(null)).toBe(false);
  });

  it("is wired through that answer on both doors of the page", () => {
    // The row menu (ProjectNav in the rail and in the drawer) and the header menu.
    const page = readFileSync(join(fileURLToPath(new URL("..", import.meta.url)), "page.tsx"), "utf8");
    expect(page).toContain("const pickerOn = stylePickerOffered(sprintsOn);");
    expect(page.match(/onWorkStyle=\{pickerOn \? setWorkStyleFor : undefined\}/g)?.length).toBe(2);
    expect(page).not.toMatch(/onWorkStyle=\{setWorkStyleFor\}/);
    expect(page).toMatch(/\{pickerOn \? \(\s*<button/);
  });
});
