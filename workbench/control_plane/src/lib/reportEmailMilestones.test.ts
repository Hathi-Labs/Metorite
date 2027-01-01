/**
 * WS-39 EM-13a: the email and the download of the section `milestones`.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.9. The body is
 * `tests/fixtures/report_milestones.json`, one reply of the render route.
 * `tests/unit/test_projects_report_milestones.py` prints the same file as the
 * chat does. Both assert the answer of the server, so the two cannot differ.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { type RenderedReport, reportDocument, reportEmail, reportLayout } from "./reportEmail";

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_milestones.json"), "utf-8"),
) as RenderedReport;
const PLAN = BODY.sections.milestones!;

describe("the project status report as a message", () => {
  it("opens with the answer of the server", () => {
    const [answer, ...rest] = reportLayout(BODY).parts;
    expect(answer.head).toEqual({ lead: PLAN.answer, strong: true });
    expect(answer.notes).toEqual([PLAN.summary]);
    expect(rest.map((p) => p.head.lead)).toEqual([
      "The plan",
      "What holds it up",
      "What changed",
      "Where the effort went",
    ]);
    expect(reportEmail(BODY).text).toContain(`${PLAN.answer}\n  ${PLAN.summary}\n`);
  });

  it("says each row in words", () => {
    const text = reportEmail(BODY).text;
    for (const line of [
      "Design signed off: Late. 5 Dec. 1 of 3 tasks done.",
      "Staff hired: No date. 0 of 2 tasks done.",
      "Café opens: No tasks yet. 20 Feb 2027, first 13 Feb 2027. No tasks.",
      "1 milestone is not shown, because you cannot see it.",
      "Approve the floor plan: 12 days late · Design signed off · Asha Rao",
      "Install the counter: Due 28 Jan 2027 · A milestone that you cannot see · No owner yet",
      "What changed (14 to 20 Dec)",
      "Lease signed was met. 14 Dec, 10 days late.",
      "Carpentry <complete> moved 10 days later, 5 to 15 Jan 2027. In 2 steps, on 14 and 16 Dec.",
      "No milestone: 4",
      "4 of the 13 finished tasks belong to no milestone.",
    ]) {
      expect(text).toContain(line);
    }
  });

  it("holds no colour, no chart and no markup of a member", () => {
    const { html } = reportEmail(BODY);
    expect(html).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(|hsl\(|style=|[\u2588\u2591]/i);
    expect(html).toContain("Carpentry &lt;complete&gt;");
    expect(html).not.toContain("<complete>");
    expect(reportDocument(BODY).markdown).toContain("Carpentry \\<complete\\>");
  });

  it("reads the period, so the message names the days", () => {
    expect(reportLayout(BODY).period).toContain("14 – 20 Dec 2026");
  });

  it("prints a milestone that was met with no date, when the day is hidden", () => {
    const [met, ...rest] = PLAN.changed.rows;
    const text = reportEmail({
      ...BODY,
      sections: { milestones: { ...PLAN, changed: { ...PLAN.changed, rows: [{ ...met, detail: "" }, ...rest] } } },
    }).text;
    expect(text).toMatch(/Lease signed was met\.\n/);
  });

  it("says the words of the server for a project with no milestone", () => {
    for (const answer of [
      "This project has no milestone yet.",
      "Milestones belong to one project. Choose a project for this report.",
    ]) {
      const none = { ...BODY, sections: { milestones: { ...PLAN, total: 0, answer, summary: "", milestones: [] } } };
      for (const said of [reportEmail(none).text, reportEmail(none).html, reportDocument(none).markdown]) {
        expect(said).toContain(answer);
        expect(said).not.toMatch(/All clear|Nothing needs attention/i);
      }
    }
  });

  it("cuts a long list in the email and says so, and the file keeps every row", () => {
    const row = PLAN.changed.rows[0];
    const long: RenderedReport = {
      ...BODY,
      sections: {
        milestones: {
          ...PLAN,
          changed: {
            ...PLAN.changed,
            rows: Array.from({ length: 14 }, (_, i) => ({ ...row, title: `Task ${i}` })),
          },
        },
      },
    };
    expect(reportEmail(long).text).toContain("…and 4 more rows");
    expect(reportEmail(long).text).not.toContain("Task 13");
    expect(reportDocument(long).markdown).toContain("Task 13");
  });

  it("keeps each row of what holds it up, so the task that a state names stays", () => {
    const [late, risk] = PLAN.holds_up.rows;
    const rows = [
      ...Array.from({ length: 19 }, (_, i) => ({ ...late, title: `Late ${i}` })),
      { ...risk, title: "The task of the state" },
    ];
    const { text } = reportEmail({
      ...BODY,
      sections: { milestones: { ...PLAN, holds_up: { ...PLAN.holds_up, rows } } },
    });
    expect(text).toContain("The task of the state: Due 28 Jan 2027");
    for (const r of rows) expect(text).toContain(`${r.title}: `);
    expect(text).not.toContain("more row");
  });
});
