/**
 * WS-39 EM-13a: how the app draws the report section `milestones`.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.9. The body is the shared
 * fixture that the email test and the chat test read, so the three surfaces
 * say one answer. Rendered through `react-dom/server`, as
 * `reportVisuals.test.ts` does.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { MilestoneReport, RenderedReportBody } from "../lib/api";
import { classicPartsLine, REPORT_SECTIONS, sectionGroups } from "../lib/reportBuilder";
import { MilestoneReportPanel } from "./MilestoneReportPanel";
import { RenderedBody } from "./ReportsView";

/** The hook reads false in a server render, so the test holds the answer. */
const flag = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/useMilestoneFlag", () => ({ useMilestoneFlag: () => flag.on }));

const PLAN = (
  JSON.parse(
    readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_milestones.json"), "utf-8"),
  ) as RenderedReportBody
).sections.milestones as MilestoneReport;

const draw = (data: MilestoneReport) =>
  renderToStaticMarkup(createElement(MilestoneReportPanel, { data }));
const words = (html: string) =>
  html
    .replace(/<[^>]*>/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/\s+/g, " ");

describe("the milestones section in the app", () => {
  it("opens with the answer, then the five parts in order", () => {
    const text = words(draw(PLAN));
    const places = [
      PLAN.answer,
      PLAN.summary,
      "The plan",
      "What holds it up",
      "What changed",
      "Where the effort went",
    ].map((w) => text.indexOf(w));
    expect(places.every((p) => p >= 0)).toBe(true);
    expect([...places].sort((a, b) => a - b)).toEqual(places);
  });

  it("draws one lane for each milestone, with today and the first date", () => {
    const html = draw(PLAN);
    const dated = PLAN.milestones.filter((m) => m.due_on);
    const moved = PLAN.milestones.filter((m) => m.first_on);
    expect(html.match(/data-today/g)).toHaveLength(PLAN.milestones.length);
    expect(html.match(/data-mark/g)).toHaveLength(dated.length);
    expect(html.match(/data-first/g)).toHaveLength(moved.length);
    expect(html).toContain("The first date, before it moved");
  });

  it("says each state as a word, and never by colour alone", () => {
    const text = words(draw(PLAN));
    for (const m of PLAN.milestones) if (m.state) expect(text).toContain(m.state.word);
  });

  it("escapes a title that holds markup", () => {
    expect(draw(PLAN)).not.toContain("<complete>");
    expect(words(draw(PLAN))).toContain("Carpentry <complete>");
  });

  it("holds each month name in its room, so a long one is left out whole", () => {
    const names = draw(PLAN).match(/<span class="[^"]*" style="left:[\d.]+%;width:[\d.]+%" data-month="true">/g) ?? [];
    expect(names.length).toBeGreaterThan(2);
    for (const name of names) expect(name).toContain("flex-wrap overflow-hidden");
  });

  it("draws an empty body with no axis", () => {
    const html = draw({
      ...PLAN,
      today: null,
      answer: "This project has no milestone.",
      summary: "",
      milestones: [],
      lines: [],
      holds_up: { total: 0, hidden: 0, rows: [], lines: [] },
      changed: { rows: [], hidden: 0, lines: [] },
      effort: { total: 0, hidden: 0, none: 0, line: "", rows: [], lines: [] },
    } as MilestoneReport);
    expect(words(html)).toContain("This project has no milestone.");
    expect(html).not.toContain("data-today");
  });
});

describe("a project with no milestone", () => {
  const LINE = "This project has no milestone yet, so the report shows the classic parts.";
  const body = (sections: string[], more: object = {}, project_id: string | null = "p1") =>
    ({
      report: { id: "r1", project_id, name: "Office status", config: { sections } },
      period_start: "2026-12-01",
      period_end: "2026-12-07",
      sections: { conflicts: { total: 0, rows: [] }, ...more },
    }) as unknown as RenderedReportBody;

  it("says why the classic parts stand there", () => {
    expect(classicPartsLine(body(["milestones"]), true)).toBe(LINE);
  });

  it("says nothing with the flag off, with a plan, or when nobody asked for one", () => {
    expect(classicPartsLine(body(["milestones"]), false)).toBeNull();
    expect(classicPartsLine(body(["milestones"], { milestones: PLAN }), true)).toBeNull();
    expect(classicPartsLine(body(["conflicts"]), true)).toBeNull();
    expect(classicPartsLine(body(["milestones"], {}, null), true)).toBeNull();
  });

  it("says the words of the server in a report that keeps the part", () => {
    const answer = "Milestones belong to one project. Choose a project for this report.";
    const none = { milestones: { ...PLAN, total: 0, answer, milestones: [] } };
    const page = (more: object) =>
      words(renderToStaticMarkup(createElement(RenderedBody, { body: body(["milestones"], more) })));
    expect(page(none)).toContain(answer); // with another part
    const alone = { ...body(["milestones"]), sections: none } as unknown as RenderedReportBody;
    expect(words(renderToStaticMarkup(createElement(RenderedBody, { body: alone })))).toContain(answer);
  });

  it("never says All clear for a report that holds only an empty plan", () => {
    const show = (sections: object) =>
      words(
        renderToStaticMarkup(
          createElement(RenderedBody, {
            body: { ...body(["milestones"]), sections } as unknown as RenderedReportBody,
          }),
        ),
      );
    for (const answer of [
      "This project has no milestone yet.",
      "Milestones belong to one project. Choose a project for this report.",
    ]) {
      const milestones = { ...PLAN, total: 0, answer, milestones: [] };
      const alone = show({ milestones });
      expect(alone.split(answer)).toHaveLength(2);
      expect(alone).not.toMatch(/All clear|Nothing needs attention/);
      // Each other report keeps its card.
      expect(show({ milestones, conflicts: { total: 0, rows: [] } })).toContain("All clear");
    }
  });

  it("stands above the parts on screen, one time, and only with the flag on", () => {
    const page = () =>
      words(renderToStaticMarkup(createElement(RenderedBody, { body: body(["milestones"]) })));
    flag.on = true;
    expect(page().split(LINE)).toHaveLength(2);
    flag.on = false;
    expect(page()).not.toContain(LINE);
  });
});

describe("the preview of an edit", () => {
  it("names the saved report, so the server accepts a section that it already has", () => {
    const view = readFileSync(resolve(__dirname, "ReportsView.tsx"), "utf-8");
    const call = view.slice(view.indexOf("projectsApi.previewReport({"));
    expect(call.slice(0, 300)).toContain("...(editing ? { report_id: editing.id } : {}),");
  });
});

describe("the builder tile", () => {
  const tiles = (on?: boolean) => sectionGroups(on).flatMap((g) => g.sections.map((s) => s.key));

  it("shows only where the plan view is on", () => {
    expect(tiles()).not.toContain("milestones");
    expect(tiles(true)).toContain("milestones");
    // EM-13d: `date_moves` shows where `milestones` does.
    expect(tiles(true).filter((k) => k !== "milestones" && k !== "date_moves")).toEqual(tiles());
    expect([...tiles(true)].sort()).toEqual(
      // EM-13b: `all_projects` has its own switch. EM-13e: the client update has no tile.
      REPORT_SECTIONS.map((s) => s.key)
        .filter((k) => k !== "all_projects" && k !== "client_update")
        .sort()
    );
  });
});
