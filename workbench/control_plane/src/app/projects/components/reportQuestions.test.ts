/**
 * WS-39 EM-13c: a new report starts from a question (`projects_reports.md` §6.11).
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ReportTemplate } from "../lib/api";
import {
  QUESTION_PROMPT,
  builderStateFromTemplate,
  configFor,
  newBuilderState,
  overviewState,
  reportQuestions,
  saveAsReportState,
  startsBlank,
  withQuestion,
} from "../lib/reportBuilder";
import { ReportQuestions } from "./ReportQuestions";
import { ReportBuilder } from "./ReportsView";

const t = (key: string, more: Partial<ReportTemplate>): ReportTemplate => ({
  key,
  name: key,
  question: `${key}?`,
  scope_kinds: ["project", "org"],
  available: true,
  sections: ["finished"],
  weeks: 1,
  skip_current_week: false,
  ...more,
});
const STATUS = t("status", { scope_kinds: ["project"], sections: ["milestones"], weeks: 2 });
const ALL = t("all", { scope_kinds: ["org"], sections: ["all_projects"] });
const ONE = t("one", {
  scope_kinds: ["person"],
  sections: ["finished", "pulse"],
  weeks: 4,
  requires_subject: "person",
});
const TEAM = t("team", { scope_kinds: ["team", "project", "org"], sections: ["pulse"] });
const LATER = t("later", { available: false, sections: undefined });
const LIST = [TEAM, STATUS, ONE, ALL, LATER];
const person = { kind: "person", email: "asha@example.test" } as const;
const team = { kind: "team", slug: "ops" } as const;

describe("the questions", () => {
  it("are the live templates of the server, in its order", () => {
    expect(reportQuestions(LIST).map((q) => q.key)).toEqual(["team", "status", "one", "all"]);
    expect(reportQuestions(undefined)).toEqual([]);
  });

  it("show the question first, and say which one is chosen", () => {
    const html = renderToStaticMarkup(
      createElement(ReportQuestions, {
        questions: reportQuestions(LIST),
        value: "status",
        onChoose: () => undefined,
      }),
    );
    expect(html.match(/role="radio"/g)).toHaveLength(4);
    expect(html.match(/aria-checked="true"/g)).toHaveLength(1);
    expect(html.indexOf("status?")).toBeLessThan(html.indexOf(">status<"));
    expect(html).not.toContain("later");
  });
});

describe("a choice of a question", () => {
  it("brings the parts and the period, and keeps the project and a typed name", () => {
    const before = { ...newBuilderState(), projectId: "p1", includeSubtree: false };
    const status = withQuestion(before, STATUS);
    expect(configFor(status)).toMatchObject({
      sections: ["milestones"],
      weeks: 2,
      template: "status",
      include_subtree: false,
    });
    expect([status.projectId, status.name]).toEqual(["p1", "status"]);
    const named = withQuestion({ ...before, name: "Mine", nameTouched: true }, STATUS);
    expect([named.name, named.nameTouched]).toEqual(["Mine", true]);
  });

  it("drops a project that the question cannot use", () => {
    const all = withQuestion({ ...newBuilderState(), projectId: "p1", includeSubtree: false }, ALL);
    expect([all.projectId, all.includeSubtree]).toEqual([null, true]);
  });

  it("keeps a person or a team only where the question takes one", () => {
    const about = (subject: typeof person | typeof team, q: ReportTemplate) =>
      withQuestion({ ...newBuilderState(), subject, subjectTouched: true }, q);
    expect(about(person, ONE).subject).toEqual(person);
    expect(about(team, ONE).subject).toBeNull();
    expect(about(team, TEAM).subject).toEqual(team);
    expect(about(person, STATUS).subject).toBeNull();
    // Nobody chose this team, so the next question starts with no subject again.
    const derived = { ...newBuilderState(), subject: team, subjectTouched: false };
    expect(withQuestion(derived, TEAM)).toMatchObject({ subject: null, subjectTouched: false });
  });

  it("gives the parts of the new question, and never the changed ones of the last", () => {
    const changed = { ...withQuestion(newBuilderState(), TEAM), sections: ["pulse", "stuck"] };
    expect(withQuestion(changed, TEAM).sections).toEqual(["pulse"]);
    expect(withQuestion(changed, LATER)).toBe(changed);
  });
});

describe("the builder", () => {
  it("is blank only for the button New report", () => {
    expect(startsBlank(newBuilderState())).toBe(true);
    expect(startsBlank(builderStateFromTemplate(TEAM)!)).toBe(false);
    expect(startsBlank(saveAsReportState(overviewState()))).toBe(false);
    expect(startsBlank({ ...newBuilderState(), projectId: "p1" })).toBe(false);
  });

  // The server render reads the flag as off, so this is the builder of before.
  it("is the builder of before with the flag off", () => {
    const html = renderToStaticMarkup(
      createElement(ReportBuilder, {
        initial: newBuilderState(),
        editing: null,
        roots: [],
        templates: LIST,
        onSaved: () => undefined,
        onDeleted: () => undefined,
        onCancel: () => undefined,
      } as unknown as Parameters<typeof ReportBuilder>[0]),
    );
    expect(html).not.toContain("What do you want to know?");
    expect(html).not.toContain(QUESTION_PROMPT);
    expect(html).toContain("What to include");
  });

  it("asks only for a new report, where the flag is on and the templates came", () => {
    const view = readFileSync(resolve(__dirname, "ReportsView.tsx"), "utf-8");
    expect(view).toContain(
      "const asks = !inOverview && !isEdit && milestonesOn && questions.length > 0;",
    );
    expect(view).toContain("const questionPrompt = asks && !chosen ? QUESTION_PROMPT : null;");
  });
});
