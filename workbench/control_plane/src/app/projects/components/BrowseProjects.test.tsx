/** WS-64 PJM-3 (D-OP-18) — Browse projects, drawn from props in `node`. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { ProjectRow } from "../lib/api";
import { NOTHING_TO_JOIN } from "../lib/myProjects";
import { BrowseView } from "./BrowseProjects";

const SRC = fileURLToPath(new URL("../../..", import.meta.url));
const page = readFileSync(join(SRC, "app/projects/page.tsx"), "utf8").replace(/\r\n/g, "\n");
const ROWS = [{ node: { id: "c", name: "Cafe", tasks: 2 } as ProjectRow, path: ["Clients"] }];
const draw = (over: Partial<Parameters<typeof BrowseView>[0]> = {}) =>
  renderToStaticMarkup(
    <BrowseView rows={ROWS} joiningId={null} error={null} onOpen={vi.fn()} onJoin={vi.fn()} {...over} />,
  );

describe("BrowseView", () => {
  it("draws each project with its place and a Join", () => {
    const html = draw();
    expect(html).toContain("Clients · 2 open tasks");
    expect(html).toContain('aria-label="Join Cafe"');
  });
  it("says so when there is nothing to join, and shows a refusal in place", () => {
    expect(draw({ rows: [] })).toContain(NOTHING_TO_JOIN);
    expect(draw({ error: "No." })).toContain('role="alert"');
  });
});

describe("the page", () => {
  it("draws the filtered tree in both navs, and looks up in the full one", () => {
    expect(page.match(/roots=\{navRoots\}/g)).toHaveLength(2);
    expect(page).toContain("lookupRoots(spaceRoots, personal)");
  });
  it("opens a name through the nav, which also leaves the dashboard", () => {
    const at = page.indexOf("<BrowseProjects");
    expect(page.slice(at, at + 500)).toContain("navSelect(node);");
  });
  it("tells the drop which rows the rail drew", () => {
    expect(page).toContain("inFullTree(roots, drawn, movingId, target)");
  });
  it("holds the shortcuts of the page while Browse is open", () => {
    expect(page).toContain("    browsing ||");
  });
});
