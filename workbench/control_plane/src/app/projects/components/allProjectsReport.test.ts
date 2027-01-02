/**
 * WS-39 EM-13b: how the app draws the report section `all_projects`.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.10. The fixture is one reply
 * of the render route, and the chat and the email print the same one.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { AllProjectsReport, RenderedReportBody } from "../lib/api";
import { overviewFilterCount, overviewShown } from "../lib/overviewLive";
import {
  OVERVIEW_SECTIONS,
  builderStateFromTemplate,
  configFor,
  overviewAsks,
  overviewState,
  sectionGroups,
} from "../lib/reportBuilder";
import { AllProjectsPanel } from "./AllProjectsPanel";
import { RenderedBody } from "./ReportsView";

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_all_projects.json"), "utf-8"),
) as RenderedReportBody;
const ALL = BODY.sections.all_projects as AllProjectsReport;

const words = (html: string) =>
  html.replace(/<[^>]+>/g, " ").replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/\s+/g, " ");
const draw = (data: AllProjectsReport) =>
  renderToStaticMarkup(createElement(AllProjectsPanel, { data }));
const body = (sections: RenderedReportBody["sections"], layout?: "grid") =>
  renderToStaticMarkup(createElement(RenderedBody, { body: { ...BODY, sections }, layout }));

describe("the picture of all projects", () => {
  it("says the answer of the server, then each project in its order", () => {
    const text = words(draw(ALL));
    const order = [ALL.answer, ALL.summary, ...ALL.projects.flatMap((p) => [p.name, p.answer])];
    let from = 0;
    for (const one of order) {
      const at = text.indexOf(one, from);
      expect(at, one).toBeGreaterThanOrEqual(from);
      from = at;
    }
  });

  it("draws one lane for each project, and one named link for each milestone", () => {
    const html = draw(ALL);
    const marks = ALL.projects.flatMap((p) => p.milestones);
    expect(html.match(/data-today/g)).toHaveLength(ALL.projects.length);
    expect(html.match(/data-mark/g)).toHaveLength(marks.length);
    // The colour is never the only sign: the link says the state and the date.
    expect(html).toContain('aria-label="Design · Late · 5 Dec"');
    expect(html).not.toContain("data-first");
  });

  it("gives a project with no date a lane with words", () => {
    const html = draw({ ...ALL, projects: [ALL.projects[3]] });
    expect(words(html)).toContain("No date");
    expect(html).not.toContain("data-mark");
  });

  it("draws only the answer when the server sends no lane", () => {
    const html = draw({ ...ALL, answer: "There are too many.", summary: "", today: null, total: null, projects: [] });
    expect(words(html)).toContain("There are too many.");
    expect(html).not.toContain("data-today");
  });
});

describe("the Overview with the picture", () => {
  const finished = {
    projects: [{ project_id: "p", name: "Shop", completed: 3, cancelled: 0, median_hours: null }],
    total_completed: 3,
    total_cancelled: 0,
  } as unknown as RenderedReportBody["sections"]["finished"];

  it("stands above the panels of before, and draws one time", () => {
    const text = words(body({ finished, all_projects: ALL }, "grid"));
    expect(text.indexOf(ALL.answer)).toBeGreaterThanOrEqual(0);
    expect(text.indexOf(ALL.answer)).toBeLessThan(text.indexOf("Finished"));
    expect(text.split(ALL.answer)).toHaveLength(2);
    expect(words(body({ finished, all_projects: ALL })).split(ALL.answer)).toHaveLength(2);
  });

  it("is the Overview of before when no project has a milestone", () => {
    const none = { ...ALL, total: 0, answer: "No open project here has a milestone.", projects: [] };
    expect(body({ finished, all_projects: none }, "grid")).toBe(body({ finished }, "grid"));
    expect(Object.keys(overviewShown({ finished, all_projects: none }))).toEqual(["finished"]);
    // A report of this section alone says why it is empty, and not "All clear".
    const alone = words(body({ all_projects: none }));
    expect(alone).toContain("No open project here has a milestone.");
    expect(alone).not.toContain("All clear");
  });

  it("asks for the section only with the flag, and counts no filter for it", () => {
    const state = overviewState();
    expect(state.sections[0]).toBe("all_projects");
    expect(overviewAsks(state.sections, true)).toEqual([...OVERVIEW_SECTIONS]);
    expect(overviewAsks(state.sections, false)).toEqual(OVERVIEW_SECTIONS.slice(1));
    expect(overviewAsks(["all_projects"], false)).toEqual(OVERVIEW_SECTIONS.slice(1));
    expect(overviewFilterCount(state)).toBe(0);
  });

  it("offers the tile only with the flag", () => {
    const keys = (on?: boolean) =>
      sectionGroups(false, on).flatMap((g) => g.sections.map((s) => s.key));
    expect(keys()).not.toContain("all_projects");
    expect(keys(true).filter((k) => k !== "all_projects")).toEqual(keys());
  });

  it("opens the template for the whole organization", () => {
    const state = builderStateFromTemplate({
      key: "portfolio_health",
      name: "All projects",
      question: "Which projects are late, and what comes next?",
      scope_kinds: ["org"],
      available: true,
      sections: ["all_projects"],
      weeks: 1,
      skip_current_week: false,
    });
    expect(state?.projectId).toBeNull();
    expect(state && configFor(state)).toMatchObject({
      sections: ["all_projects"],
      template: "portfolio_health",
    });
  });
});
