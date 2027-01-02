/**
 * WS-39 EM-13d: the email and the download of the section `date_moves`.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.12. The body is
 * `tests/fixtures/report_date_moves.json`, and
 * `tests/unit/test_projects_report_date_moves.py` prints the same file as the
 * chat does.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { type RenderedReport, reportDocument, reportEmail, reportLayout } from "./reportEmail";

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_date_moves.json"), "utf-8"),
) as RenderedReport;
const BACK = BODY.sections.date_moves!;

describe("the look back as a message", () => {
  it("opens with the answer of the server, then the milestones, then the moves", () => {
    const [answer, each, moves] = reportLayout(BODY).parts;
    expect(answer.head).toEqual({ lead: BACK.answer, strong: true });
    expect(answer.notes).toEqual([BACK.summary]);
    expect(each.items[0]).toBe("Opening: Moved 31 days later, 15 Jan 2027 to 15 Feb 2027. At risk now.");
    expect(each.items[4]).toBe("Review: Did not move. No date.");
    expect(moves.head).toEqual({ lead: "Each move", strong: true, extra: BACK.period });
    expect(moves.items[0]).toBe(
      "Opening moved 17 days later, 29 Jan 2027 to 15 Feb 2027. 7 Dec, by Asha Rao." +
        " In the 7 days before: 4 tasks added, 1 finished.",
    );
    for (const said of [reportEmail(BODY).text, reportDocument(BODY).markdown]) {
      expect(said).toContain(BACK.answer);
    }
  });

  it("holds no colour and no chart", () => {
    expect(reportEmail(BODY).html).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(|hsl\(|style=|[\u2588\u2591]/i);
  });

  it("says one line for a plan with no move, and the line of the server", () => {
    const line = "The report does not show a milestone whose date changed more than 100 times.";
    const still: RenderedReport = {
      ...BODY,
      sections: { date_moves: { ...BACK, lines: [line], moves: { total: 0, rows: [], lines: [] } } },
    };
    const parts = reportLayout(still).parts;
    expect(parts.map((p) => p.head.lead)).toEqual([BACK.answer, "Each milestone"]);
    expect(parts[1].notes).toEqual([line]);
  });
});
