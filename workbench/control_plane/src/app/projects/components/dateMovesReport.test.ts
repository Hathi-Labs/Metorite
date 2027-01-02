/**
 * WS-39 EM-13d: how the app draws the report section `date_moves`.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.12. The fixture is one reply
 * of the render route, and the chat and the email print the same one.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { DateMovesReport, RenderedReportBody } from "../lib/api";
import { MAX_LINES, spreadNames, trendDays, trendOf } from "../lib/dateMovesChart";
import { sectionGroups } from "../lib/reportBuilder";
import { DateMovesPanel } from "./DateMovesPanel";
import { RenderedBody } from "./ReportsView";

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_date_moves.json"), "utf-8"),
) as RenderedReportBody;
const BACK = BODY.sections.date_moves as DateMovesReport;
const words = (html: string) =>
  html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
const draw = (data: DateMovesReport) => renderToStaticMarkup(createElement(DateMovesPanel, { data }));

describe("the picture of the moves", () => {
  const trend = trendOf(BACK);
  const line = (title: string) => trend.lines.find((l) => l.row.title === title)!;

  it("draws one line for each milestone with a date, and a mark for each change", () => {
    expect(trend.lines.map((l) => l.row.title)).toEqual(["Opening", "Design", "Permit", "Lease signed"]);
    expect(trend.lines.map((l) => l.marks.length)).toEqual([2, 1, 2, 0]);
  });

  it("goes up for a later date, in steps", () => {
    const [first, second] = line("Opening").marks;
    expect(second.y).toBeLessThan(first.y);
    expect(line("Opening").path).toMatch(/^M0 [\d.]+H[\d.]+V[\d.]+H[\d.]+V[\d.]+H100$/);
    // A date that held is one flat line, and one that came back ends where it began.
    expect(line("Lease signed").path).toMatch(/^M0 [\d.]+H100$/);
    const back = line("Permit").path.match(/^M([\d.]+) ([\d.]+)H[\d.]+V[\d.]+H[\d.]+V([\d.]+)H100$/)!;
    expect(Number(back[1])).toBeGreaterThan(0);
    expect(back[3]).toBe(back[2]);
  });

  it("leaves a gap for the time with no date", () => {
    const gap = { ...BACK.milestones[0], points: [
      { on: "2026-09-28", due: "2027-01-15" },
      { on: "2026-10-28", due: null },
      { on: "2026-11-28", due: "2027-02-15" },
      { on: "2026-12-17", due: "2027-02-15" },
    ] };
    const { path } = trendOf({ ...BACK, milestones: [gap] }).lines[0];
    expect(path).toMatch(/^M0 [\d.]+H[\d.]+M[\d.]+ [\d.]+H100$/);
  });

  it("counts the milestones that it does not draw", () => {
    const many = Array.from({ length: MAX_LINES + 3 }, (_, i) => ({ ...BACK.milestones[0], id: `m${i}` }));
    const got = trendOf({ ...BACK, milestones: many });
    expect([got.lines.length, got.left]).toEqual([MAX_LINES, 3]);
    // The picture of the fixture leaves out the one with no date, and says so.
    expect(trendOf(BACK).left).toBe(1);
    expect(words(draw(BACK))).toContain("The table shows 1 more.");
    const none = { ...BACK, milestones: [BACK.milestones[4]] };
    expect(trendOf(none).lines).toEqual([]);
    expect(words(draw(none))).toContain("No milestone has a date in this period. The table shows 1 more.");
  });

  it("keeps the names apart, in their order and in the box", () => {
    expect(spreadNames([50, 50, 10], 8)).toEqual([50, 58, 10]);
    const low = spreadNames([99, 98, 97], 8);
    expect(low).toEqual([100, 92, 84]);
  });

  it("names the days under it, also for one day", () => {
    expect(trendDays("2026-09-28", "2026-12-17")).toEqual(["2026-09-28", "2026-11-07", "2026-12-17"]);
    expect(trendDays("2026-12-14", "2026-12-14")).toEqual(["2026-12-14"]);
    const day = BACK.from_on!;
    const one = { ...BACK.milestones[3], points: [{ on: day, due: "2026-10-20" }, { on: day, due: "2026-10-20" }] };
    expect(trendOf({ ...BACK, to_on: day, milestones: [one] }).lines[0].path).toMatch(/^M0 [\d.]+H100$/);
    // Made on the last day: a short line, and not a point that nobody sees.
    const last = BACK.to_on!;
    const young = { ...one, points: one.points.map((p) => ({ ...p, on: last })) };
    expect(trendOf({ ...BACK, milestones: [young] }).lines[0].path).toMatch(/^M97 [\d.]+H100$/);
  });
});

describe("the panel", () => {
  it("says the answer, then each move with its facts", () => {
    const text = words(draw(BACK));
    expect(text.indexOf(BACK.answer)).toBeLessThan(text.indexOf("Each move "));
    for (const m of BACK.moves.rows) {
      expect(text).toContain(m.text);
      expect(text).toContain(m.span);
      if (m.around) expect(text).toContain(`${m.detail}. ${m.around}`);
    }
  });

  it("gives a narrow pane one lane for each milestone, with the real today", () => {
    const html = draw(BACK);
    expect(html.match(/data-today/g)).toHaveLength(BACK.milestones.length);
    expect(html.match(/data-first/g)).toHaveLength(2);
    expect(html).toContain('title="Before: 15 Jan 2027"');
    // The period can end before today. "Today" then stays where today is.
    const at = (data: DateMovesReport) => draw(data).match(/data-today[^>]*style="([^"]*)"|style="([^"]*)"[^>]*data-today/)![0];
    expect(at({ ...BACK, to_on: "2026-12-06" })).toBe(at(BACK));
  });

  it("names each milestone of the picture as a link, and hides only the drawing", () => {
    const wide = draw(BACK).split('class="@lg:hidden"')[0];
    for (const title of ["Opening", "Design", "Permit", "Lease signed"]) {
      expect(wide).toMatch(new RegExp(`<a [^>]*title="${title}"`));
    }
    expect(wide).toContain("Moved and came back");
    expect(wide).not.toContain('data-trend="true" aria-hidden');
  });

  it("never draws a date that moved in gray", () => {
    for (const state of [null, { code: "no_tasks", word: "No tasks yet" }]) {
      const html = draw({ ...BACK, milestones: [{ ...BACK.milestones[0], state }] });
      expect(html).toMatch(/<path[^>]*class="text-foreground"[^>]*data-line/);
    }
  });

  it("says one line for a project with no milestone", () => {
    const answer = "This project has no milestone yet.";
    const html = renderToStaticMarkup(
      createElement(RenderedBody, {
        body: { ...BODY, sections: { date_moves: {
          ...BACK, total: 0, answer, summary: "", from_on: null, to_on: null, milestones: [],
          lines: [], moves: { total: 0, rows: [], lines: [] },
        } } },
      }),
    );
    expect(words(html)).toContain(answer);
    expect(html).not.toContain("All clear");
  });

  it("has a tile only where the milestones have one", () => {
    const keys = (on: boolean) => sectionGroups(on).flatMap((g) => g.sections.map((s) => s.key));
    expect(keys(true)).toContain("date_moves");
    expect(keys(false)).not.toContain("date_moves");
  });
});
