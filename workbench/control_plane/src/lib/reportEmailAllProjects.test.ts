/**
 * WS-39 EM-13b: the email and the download of the section `all_projects`.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.10. The body is
 * `tests/fixtures/report_all_projects.json`, and
 * `tests/unit/test_projects_report_all_projects.py` prints the same file as the
 * chat does.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { type RenderedReport, reportDocument, reportEmail, reportLayout } from "./reportEmail";

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_all_projects.json"), "utf-8"),
) as RenderedReport;
const ALL = BODY.sections.all_projects!;
const many = (count: number, lines: string[] = []): RenderedReport => ({
  ...BODY,
  sections: {
    all_projects: {
      ...ALL,
      total: count,
      lines,
      projects: Array.from({ length: Math.min(count, 50) }, (_, i) => ({ ...ALL.projects[0], name: `Project ${i}` })),
    },
  },
});

describe("all projects as a message", () => {
  it("opens with the answer of the server, then one row for each project", () => {
    const [answer, each] = reportLayout(BODY).parts;
    expect(answer.head).toEqual({ lead: ALL.answer, strong: true });
    expect(answer.notes).toEqual([ALL.summary]);
    expect(each.head.lead).toBe("Each project");
    expect(each.items).toEqual(ALL.projects.map((p) => `${p.name}: ${p.answer} ${p.progress}.`));
    expect(each.notes).toEqual([]);
    for (const said of [reportEmail(BODY).text, reportDocument(BODY).markdown]) {
      expect(said).toContain(ALL.answer);
    }
  });

  it("holds no colour and no chart", () => {
    expect(reportEmail(BODY).html).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(|hsl\(|style=|[\u2588\u2591]/i);
  });

  it("counts the rest one time, from the total of the server", () => {
    expect(reportLayout(many(11)).parts[1].notes).toEqual(["…and 1 more project"]);
    // 50 lanes come, and the email prints 10 of 53.
    const cut = reportLayout(many(53, ["And 3 projects more."])).parts[1];
    expect(cut.items).toHaveLength(10);
    expect(cut.notes).toEqual(["…and 43 more projects"]);
  });
});
