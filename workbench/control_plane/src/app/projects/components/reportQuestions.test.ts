/**
 * WS-39 EM-13c: a new report starts from a question (`projects_reports.md` §6.11).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { ReportTemplate } from "../lib/api";
import {
  QUESTION_PROMPT,
  builderStateFromTemplate,
  configFor,
  newBuilderState,
  reportQuestions,
  saveAsReportState,
  sectionName,
  withQuestion,
} from "../lib/reportBuilder";
const flag = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/useMilestoneFlag", () => ({ useMilestoneFlag: () => flag.on }));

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

  it("the arrow keys move only the focus, and a second click changes nothing", () => {
    const onChoose = vi.fn();
    // No hook in it, so a call gives the rows with their handlers.
    const group = ReportQuestions({ questions: reportQuestions(LIST), value: "status", onChoose });
    const rows = group.props.children as React.ReactElement<
      React.ButtonHTMLAttributes<HTMLButtonElement>
    >[];
    expect(rows.map((r) => r.props.tabIndex)).toEqual([-1, 0, -1, -1]);
    const focus = rows.map(() => vi.fn());
    const preventDefault = vi.fn();
    const press = (i: number, key: string) =>
      rows[i].props.onKeyDown!({
        key,
        preventDefault,
        currentTarget: { parentElement: { querySelectorAll: () => focus.map((f) => ({ focus: f })) } },
      } as unknown as React.KeyboardEvent<HTMLButtonElement>);
    press(1, "ArrowDown");
    press(0, "ArrowUp");
    press(1, "Enter");
    expect(focus.map((f) => f.mock.calls.length)).toEqual([0, 0, 1, 1]);
    expect(preventDefault).toHaveBeenCalledTimes(2);
    rows[1].props.onClick!({} as never);
    expect(onChoose).not.toHaveBeenCalled();
    rows[2].props.onClick!({} as never);
    expect(onChoose).toHaveBeenCalledWith(ONE);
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
    // The choice went with the person, so a lead gets the team again later.
    expect(about(person, STATUS).subjectTouched).toBe(false);
    // Nobody chose this team, so the next question starts with no subject again.
    const derived = { ...newBuilderState(), subject: team, subjectTouched: false };
    expect(withQuestion(derived, TEAM)).toMatchObject({ subject: null, subjectTouched: false });
  });

  it("gives the parts of the new question, and never the changed ones of the last", () => {
    const changed = { ...withQuestion(newBuilderState(), TEAM), sections: ["pulse", "stuck"] };
    expect(withQuestion(changed, TEAM).sections).toEqual(["pulse"]);
    expect(withQuestion(changed, LATER)).toBe(changed);
  });

  it("keeps a chosen Everyone, so the team of a lead does not come back", () => {
    const everyone = { ...newBuilderState(), subject: null, subjectTouched: true };
    const back = withQuestion(withQuestion(everyone, STATUS), TEAM);
    expect(back).toMatchObject({ subject: null, subjectTouched: true });
  });
});

describe("the builder", () => {
  type Props = Parameters<typeof ReportBuilder>[0];
  const draw = (on: boolean, more: Partial<Props> = {}) => {
    flag.on = on;
    return renderToStaticMarkup(
      createElement(ReportBuilder, {
        initial: newBuilderState(),
        editing: null,
        roots: [],
        templates: LIST,
        onSaved: () => undefined,
        onDeleted: () => undefined,
        onCancel: () => undefined,
        ...more,
      } as Props),
    );
  };
  const saveOff = (html: string) =>
    /<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Save report/.test(html);

  it("asks the question first for the button New report, and cannot save yet", () => {
    const html = draw(true, { startBlank: true });
    expect(html).toContain("What do you want to know?");
    expect(html).toContain(QUESTION_PROMPT);
    expect(html).not.toContain("Who is it about?");
    expect(html).toContain("Choose the parts yourself");
    expect(html).not.toContain("How long it took");
    expect(saveOff(html)).toBe(true);
  });

  it("shows a template at once, with its question checked and the parts folded", () => {
    const html = draw(true, { initial: builderStateFromTemplate(TEAM)! });
    expect(html).not.toContain(QUESTION_PROMPT);
    expect(html.match(/aria-checked="true"/g)).toHaveLength(1);
    expect(html).toContain("Who is it about?");
    expect(html).not.toContain("How long it took");
    expect(saveOff(html)).toBe(false);
  });

  it("shows Save as report at once with the parts open, also with the default parts", () => {
    // The same values as a blank report. Only `startBlank` tells them apart.
    const html = draw(true, { initial: saveAsReportState(newBuilderState()) });
    expect(html).not.toContain(QUESTION_PROMPT);
    expect(html).not.toContain('aria-checked="true"');
    expect(html).toContain("How long it took");
    expect(saveOff(html)).toBe(false);
  });

  it("says that a part went off when the fold is closed", () => {
    const initial = { ...withQuestion(newBuilderState(), TEAM), sections: ["pulse", "milestones", "outlook"] };
    expect(draw(true, { initial })).not.toContain("Off for a person or team:");
    expect(draw(true, { initial: { ...initial, subject: team } })).toContain(
      `Off for a person or team: ${sectionName("milestones")}, ${sectionName("outlook")}.`,
    );
  });

  it("is the builder of before for an edit, with the flag off, or with no template", () => {
    const saved = {
      id: "r1", project_id: null, scope: "portfolio", name: "Mine", schedule: null,
      config: { weeks: 1, skip_current_week: true, include_subtree: true, sections: ["finished"] },
      created_by: "a@example.test", created_at: "2026-12-01T00:00:00Z",
    } as unknown as Props["editing"];
    for (const html of [
      draw(true, { editing: saved }),
      draw(false, { startBlank: true }),
      draw(true, { startBlank: true, templates: undefined }),
    ]) {
      expect(html).not.toContain("What do you want to know?");
      expect(html).not.toContain(QUESTION_PROMPT);
      expect(html).toContain("What to include");
    }
  });
});
