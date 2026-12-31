/**
 * WS-39 LOG-1 (task 7213) — the history of a project on the screen.
 *
 * Spec: `project-docs/specs/project_management_app.md` §3.8a.9 and §3.8a.10.
 * The server half is `tests/unit/test_project_history_r8.py`. This file holds
 * the words, the pages, each state of the line and of the dialog, and the
 * switch: no `history: true`, no line and no menu entry.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import NodeDashboard from "../components/NodeDashboard";
import { HistoryLineView, HistoryView } from "../components/ProjectHistory";
import type { NodeSummary, ProjectRow } from "./api";
import {
  didWhat,
  historyDay,
  historyName,
  type HistoryRow,
  historyTime,
  type ProjectHistory,
  shownPages,
  sideWords,
  viaWords,
} from "./projectHistory";
import { projectMenuItems } from "./projectMenu";

const PRIYA = { address: "priya@acme.test", name: "Priya Rao" };

function row(over: Partial<HistoryRow> = {}): HistoryRow {
  return {
    id: "r1",
    at: "2026-11-03T18:45:00+00:00",
    by: PRIYA,
    via: null,
    text: "Renamed the project",
    changes: [{ label: "Name", old: "Launch", new: "Launch 2027" }],
    ...over,
  };
}

function page(over: Partial<ProjectHistory> = {}): ProjectHistory {
  return {
    created_by: PRIYA,
    created_at: "2026-11-03T18:45:00+00:00",
    lead: { address: "sam@acme.test", name: "Sam Lee" },
    rows: [row()],
    next: null,
    ...over,
  };
}

const noop = () => {};
/** The words that a reader sees, with each tag as one space. */
const words = (html: string) =>
  html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

const line = (over: Partial<Parameters<typeof HistoryLineView>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(HistoryLineView, { data: page(), error: null, onRetry: noop, onOpen: noop, ...over }),
  );
const list = (over: Partial<Parameters<typeof HistoryView>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(HistoryView, { rows: [row()], error: null, onRetry: noop, ...over }),
  );

describe("the words of a row", () => {
  it("names the channel only when it is not the app", () => {
    expect(viaWords("chat")).toBe("in chat");
    expect(viaWords("agent")).toBe("by an agent");
    expect(viaWords("import")).toBe("by an import");
    expect(viaWords("automation")).toBe("automatically");
    for (const quiet of [null, undefined, "", "app", "toString"]) expect(viaWords(quiet)).toBeNull();
  });

  it("shows a name and never a raw subject", () => {
    expect(historyName(PRIYA)).toBe("Priya Rao");
    expect(historyName({ address: "old.member@acme.test", name: null })).toBe("old.member");
    expect(historyName({ address: "agent:projects", name: null })).not.toContain("agent:");
    expect(historyName({ address: "system", name: "Acme OS" })).toBe("Acme OS");
    expect(historyName(null)).toBe("Someone");
  });

  it("puts the person before the words, and names an empty side", () => {
    expect(didWhat("Renamed the project")).toBe("renamed the project");
    expect(didWhat("")).toBe("changed the project");
    expect(sideWords(null)).toBe("Empty");
    expect(sideWords("Launch")).toBe("Launch");
  });

  it("shows the reader's own day, and the year only when it is another one", () => {
    const at = "2026-11-03T18:45:00+00:00";
    const now = new Date("2026-12-30T10:00:00Z");
    expect(historyDay(at, now, "UTC")).toBe("3 November");
    expect(historyDay(at, now, "Asia/Kolkata")).toBe("4 November");
    expect(historyTime(at, now, "Asia/Kolkata")).toBe("4 November at 00:15");
    expect(historyDay(at, new Date("2027-02-01T10:00:00Z"), "UTC")).toBe("3 November 2026");
    expect(historyDay(null)).toBeNull();
    expect(historyTime("not a date")).toBe("—");
  });
});

describe("the pages", () => {
  it("adds the older rows after the first page", () => {
    const first = page({ next: "c1" });
    expect(shownPages(first, null)).toEqual({ rows: first.rows, next: "c1" });
    const shown = shownPages(first, { after: "c1", rows: [row({ id: "r2" })], next: "c2" });
    expect(shown.rows.map((r) => r.id)).toEqual(["r1", "r2"]);
    expect(shown.next).toBe("c2");
  });

  it("drops the older pages when the first page changed, so no row is missing", () => {
    const shown = shownPages(page({ next: "c9" }), { after: "c1", rows: [row({ id: "r2" })], next: null });
    expect(shown.rows.map((r) => r.id)).toEqual(["r1"]);
    expect(shown.next).toBe("c9");
  });
});

describe("the line on the Overview", () => {
  it("says who made it, when, who leads it, and opens the history", () => {
    const text = words(line());
    expect(text).toMatch(/^Created by Priya Rao on [34] November( 2026)? · Lead: Sam Lee · History$/);
  });

  it("says that there is no lead", () => {
    expect(words(line({ data: page({ lead: null }) }))).toContain("· No lead ·");
  });

  it("stays on an error and offers Try again", () => {
    const html = line({ data: undefined, error: "500" });
    expect(html).toContain('role="alert"');
    expect(words(html)).toBe("The history did not load. Try again");
    expect(html).toContain("data-project-history-line");
  });

  it("keeps the last answer when a later read fails", () => {
    expect(words(line({ error: "500" }))).toContain("Created by Priya Rao");
  });
});

describe("the dialog", () => {
  it("reads as a sentence, then old to new, then the time and the channel", () => {
    const text = words(list({ rows: [row({ via: "chat" })] }));
    expect(text).toMatch(/^Priya Rao renamed the project Name: Launch → changed to Launch 2027 /);
    expect(text).toMatch(/ · in chat$/);
    expect(words(list())).not.toContain("·");
  });

  it("says so when nothing changed, and offers Try again on an error", () => {
    expect(words(list({ rows: [] }))).toBe("No changes yet.");
    const failed = list({ rows: undefined, error: "500" });
    expect(failed).toContain('role="alert"');
    expect(words(failed)).toBe("The history did not load. Try again");
  });

  it("keeps the rows on a failed refresh, and says that they may be old", () => {
    const text = words(list({ error: "500" }));
    expect(text).toContain("This list may be old.");
    expect(text).toContain("Priya Rao renamed the project");
  });

  it("offers Show more only while there is a next page", () => {
    expect(words(list())).not.toContain("Show more");
    expect(words(list({ onMore: noop }))).toContain("Show more");
    expect(words(list({ onMore: noop, moreFailed: true }))).toContain("The older changes did not load.");
  });
});

describe("the switch", () => {
  const summary = {
    id: "p1", name: "Launch", level: "project", tasks: 0, overdue: 0,
    by_category: {}, projects: 0, children: [],
  } as unknown as NodeSummary;
  const overview = (props: object) =>
    renderToStaticMarkup(
      createElement(NodeDashboard, { summary, onOpen: noop, onNewTask: noop, ...props } as never),
    );

  it("draws the line only with the handler, and only on a project", () => {
    expect(overview({ onHistory: noop })).toContain("data-project-history-line");
    expect(overview({})).not.toContain("data-project-history-line");
    const mine = { ...summary, level: "mine" };
    expect(overview({ summary: mine, onHistory: noop })).not.toContain("data-project-history-line");
  });

  const project = { id: "p1", name: "Launch" } as ProjectRow;
  const handlers = { onSetState: noop, onArchive: noop, onUnarchive: noop, onRename: noop };
  const entry = (p: ProjectRow, extra: object) =>
    projectMenuItems(p, { ...handlers, ...extra }).find(
      (i) => i.kind === "item" && (i as { label: string }).label === "History",
    ) as { icon: string; onSelect: () => void } | undefined;

  it("offers the entry on a project, a folder and a space, and opens that row", () => {
    for (const kind of ["project", "folder", "space"]) {
      const node = { ...project, kind } as ProjectRow;
      const onHistory = vi.fn();
      const item = entry(node, { onHistory });
      expect(item, kind).toBeDefined();
      item!.onSelect();
      expect(onHistory).toHaveBeenCalledWith(node);
    }
  });

  it("has no entry without the handler, and an icon of its own", () => {
    expect(entry(project, {})).toBeUndefined();
    // Lifecycle policy has the "History" icon.
    expect(entry(project, { onHistory: noop })!.icon).toBe("ScrollText");
  });

  it("is on only when the tree says so", () => {
    const src = readFileSync(path.join(__dirname, "../page.tsx"), "utf-8");
    expect(src).toContain("const historyOn = tree.data?.history === true;");
    expect(src).toContain("onHistory={historyOn ? setHistoryOf : undefined}");
    expect(src).toMatch(/\.\.\.\(historyOn\s*\?\s*\{\s*onHistory:/);
  });
});
