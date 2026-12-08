/**
 * AH-3 fence: the Projects Home page (`navigation_shell.md` §4.6.7).
 *
 * - The route keeps the access gate of `/projects`, and no pane is the Home.
 * - The page reads nothing and draws nothing until the shell read says that
 *   `APP_HOME_ORGS` holds the org. Off, it sends the member to `/projects`.
 * - Every number in the markup is a value that the read sent: the frame on the
 *   mapped summary draws no other number, in each region and state.
 * - The page derives nothing itself: `lib/projectsHome.ts` holds each rule.
 *
 * Mutations, each turns a case red:
 *   - read with the key on before the gate opens -> "reads nothing until on".
 *   - draw `{rows.length}` in the page -> "the page sums and counts nothing".
 *   - put the old preview route back -> "the preview route is gone".
 */
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AppHomeFrame, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";
import { routeToKeep } from "@/lib/shell/lastRoute";

import type { NodeSummary } from "../lib/api";
import {
  ATTENTION_LIMIT,
  attentionRows,
  homeNumbers,
  homeSentence,
  needAttention,
  needsRows,
  recentRows,
  spaceTiles,
} from "../lib/projectsHome";

// AH-6: the body of the Home lives in `components/ProjectsHome.tsx`, and the route draws the app page.
const PAGE = readFileSync(path.join(__dirname, "..", "components", "ProjectsHome.tsx"), "utf8");

const SUMMARY: NodeSummary = {
  id: "portfolio",
  name: "All spaces",
  level: "portfolio",
  tasks: 211,
  overdue: 37,
  by_category: { todo: 150, done: 61 },
  projects: 3,
  children: [{ id: "s1", name: "Engineering", kind: "project", archived: false, tasks: 90, overdue: 13, by_category: { todo: 50, done: 40 } }],
  home_totals: { projects_active: 2, overdue: 41, due_next_7d: 13 },
  project_rows: [
    { id: "a", name: "Website", space_id: "s1", parent_id: "s1", status: "active", lead: null, tasks: 40, overdue: 6, due_next_7d: 9, by_category: { todo: 40 } },
    { id: "b", name: "Hiring", space_id: "s1", parent_id: "s1", status: "active", lead: null, tasks: 20, overdue: 0, due_next_7d: 2, by_category: { todo: 20 }, latest_update: { health: "at_risk", posted_at: "2026-12-03T10:00:00Z" } },
    { id: "c", name: "Archive", space_id: "s1", parent_id: "s1", status: "done", lead: null, tasks: 30, overdue: 0, due_next_7d: 0, by_category: { done: 30 } },
  ],
};

const ready = <T,>(data: T[]) => ({ data, loading: false, error: null });
const noop = () => {};

function frame(over: Partial<AppHomeFrameProps> = {}): AppHomeFrameProps {
  return {
    header: { app: "Projects", sentence: homeSentence(SUMMARY), job: { label: "New project", onClick: noop } },
    numbers: { read: ready(homeNumbers(SUMMARY)), empty: { message: "No projects yet." } },
    places: {
      read: ready(spaceTiles(SUMMARY).map((t) => ({ key: t.key, title: t.title, line: t.line, href: t.href }))),
      title: "Spaces",
      all: { label: "All spaces", href: "/projects?app=reports" },
      empty: { message: "No spaces yet." },
    },
    list: { title: "Need attention", read: ready(attentionRows(SUMMARY)), limit: ATTENTION_LIMIT, all: "/projects/home?attention=all", empty: { message: "No project needs attention." } },
    needs: { read: ready(needsRows({ items: [] })), all: "/projects?app=my-tasks" },
    recent: { read: ready(recentRows(SUMMARY, Date.parse("2026-12-03T10:00:00Z"))), all: "/projects?app=reports", empty: { message: "Nothing changed lately." } },
    ...over,
  };
}

describe("/projects/home: the route", () => {
  it("is gated by the feature of /projects, and is no pane", () => {
    expect(featureForPath("/projects/home")).toBe(featureForPath("/projects"));
    expect(PANES.some((p) => p.href === "/projects/home")).toBe(false);
  });

  it("the preview route of AH-1 is gone, and no Home route is kept as a last route", () => {
    expect(existsSync(path.join(__dirname, "..", "home-preview"))).toBe(false);
    expect(routeToKeep("/projects/home", PANES)).toBeNull();
    expect(routeToKeep("/projects", PANES)).toEqual({ pane: "/projects", route: "/projects" });
  });
});

describe("/projects/home: the gate (§4.6.6)", () => {
  it("reads nothing until the gate is on, and sends the member to /projects when it is off", () => {
    expect(PAGE).toContain('const on = gate === "on";');
    // Every read of the page takes a null key until the gate opens.
    const reads = PAGE.match(/useCachedResource(<[^>]*>)?\(/g) ?? [];
    expect(reads.length).toBe(2);
    expect(PAGE.match(/useCachedResource(<[^>]*>)?\(on \?/g)?.length).toBe(2);
    expect(PAGE).toMatch(/if \(gate === "off"\) router\.replace\(PANE\)/);
    expect(PAGE).toContain("const appHome = useAppHomeOn();");
  });

  it("wires Open on to the shell layout, for the pane /projects", () => {
    expect(PAGE).toContain('const PANE = "/projects";');
    expect(PAGE).toContain("openOnOf(shell.stored, PANE)");
    expect(PAGE).toContain("saveOpenOn(PANE, next)");
  });
});

describe("/projects/home: no number that the read did not give (§4.6.3 rule 1)", () => {
  const tokens = (t: string) => [...t.matchAll(/\d[\d,.]*/g)].map((m) => m[0].replace(/,/g, "").replace(/\.$/, ""));

  it("each number in the markup is a field of the summary, or a count or a sum of its rows", () => {
    const text = renderToStaticMarkup(<AppHomeFrame {...frame()} />)
      .replace(/<[^>]+>/g, " ")
      .replace(/&[a-z#0-9]+;/g, " ");
    const rows = SUMMARY.project_rows ?? [];
    const t = SUMMARY.home_totals!;
    const allowed = new Set<string>([
      // The server's totals, and the fields of each space and row.
      String(t.projects_active),
      String(t.overdue),
      String(t.due_next_7d),
      ...SUMMARY.children.flatMap((c) => [String(c.overdue), String(Math.round(((c.by_category.done ?? 0) / c.tasks) * 100))]),
      ...rows.map((r) => String(r.overdue)),
      // Two counts of rows: the list of Need attention, and the projects of a space.
      String(needAttention(rows).length),
      String(rows.length),
      // The label of the due tile names its rule.
      "7",
    ]);
    const drawn = tokens(text.replace(/\b\d+[mhdw]o? ago\b/g, ""));
    expect(drawn.length).toBeGreaterThan(3);
    for (const n of drawn) expect(allowed.has(n), `the Home drew ${n}, which no read gave`).toBe(true);
  });

  it("the page sums and counts nothing itself", () => {
    expect(PAGE).not.toMatch(/\.reduce\(|Math\.round|\{[^}]*\.length\s*\}/);
  });
});

describe("/projects/home: each region has its own state", () => {
  it("a failed summary fails its regions, and Needs me still draws", () => {
    const failed = { loading: false, error: "Could not load the spaces. Try again." };
    const m = renderToStaticMarkup(
      <AppHomeFrame
        {...frame({
          numbers: { read: failed, empty: { message: "x" } },
          places: { read: failed, title: "Spaces", all: { label: "All spaces", href: "/projects" }, empty: { message: "x" } },
          list: { title: "Need attention", read: failed, limit: 5, all: "/projects/home", empty: { message: "x" } },
        })}
      />,
    );
    expect(m.match(/data-home-error/g)?.length).toBe(3);
    expect(m).toContain("All clear");
  });

  it("a Needs me whose source failed says so, never All clear", () => {
    const failed = { loading: false, error: "Tasks did not answer, so its due tasks may be missing." };
    const m = renderToStaticMarkup(<AppHomeFrame {...frame({ needs: { read: failed, all: "/projects?app=my-tasks" } })} />);
    expect(m).toContain("did not answer");
    expect(m).not.toContain("All clear");
    const note = renderToStaticMarkup(
      <AppHomeFrame {...frame({ needs: { read: { ...ready([{ key: "r", title: "Row", href: "/x" }]), note: "Projects did not answer." }, all: "/x" } })} />,
    );
    expect(note).toContain("data-home-note");
    expect(note).toContain("Projects did not answer.");
  });

  it("an empty list says what is empty, and the list sits under the places", () => {
    const m = renderToStaticMarkup(<AppHomeFrame {...frame({ list: { title: "Need attention", read: ready([]), limit: 5, all: "/x", empty: { message: "No project needs attention." } } })} />);
    expect(m).toContain("No project needs attention.");
    expect(m.indexOf('data-home-region="places"')).toBeLessThan(m.indexOf('data-home-region="list"'));
    expect(m.indexOf('data-home-region="list"')).toBeLessThan(m.indexOf('data-home-region="needs"'));
    expect(m).toContain('id="app-home-list"');
  });
});
