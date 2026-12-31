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
import { describe, expect, it } from "vitest";

import type { MilestoneReport, RenderedReportBody } from "../lib/api";
import { REPORT_SECTIONS, sectionGroups } from "../lib/reportBuilder";
import { MilestoneReportPanel } from "./MilestoneReportPanel";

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

describe("the builder tile", () => {
  const tiles = (on?: boolean) => sectionGroups(on).flatMap((g) => g.sections.map((s) => s.key));

  it("shows only where the plan view is on", () => {
    expect(tiles()).not.toContain("milestones");
    expect(tiles(true)).toContain("milestones");
    expect(tiles(true).filter((k) => k !== "milestones")).toEqual(tiles());
    expect([...tiles(true)].sort()).toEqual(REPORT_SECTIONS.map((s) => s.key).sort());
  });
});
