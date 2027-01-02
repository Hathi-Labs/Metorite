/**
 * WS-39 EM-13e: the client update in the app, in the copy and in the files.
 *
 * Spec: `project-docs/specs/projects_reports.md` §6.13. The fixture is a body of
 * the render route, and `tests/unit/test_projects_report_client_update.py` prints
 * the same file as the chat does.
 *
 * ⚠️ This text can leave the company. So each case here asks what is NOT in it.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  type RenderedReport,
  reportDocument,
  reportEmail,
  reportLayout,
  reportText,
  sendReportEmail,
} from "@/lib/reportEmail";

import type { RenderedReportBody, ReportRow, ReportTemplate } from "../lib/api";
import {
  CLIENT_UPDATE,
  builderStateFrom,
  builderStateFromTemplate,
  clientWordsChanged,
  configFor,
  newBuilderState,
  periodKey,
  sectionGroups,
  withQuestion,
} from "../lib/reportBuilder";
import { downloadReportFile, fileDeps } from "../lib/reportFiles";
import { RenderedBody } from "./ReportsView";

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_client_update.json"), "utf-8"),
) as RenderedReportBody;
const UPDATE = BODY.sections.client_update!;
const SENT = BODY as unknown as RenderedReport;
const words = (html: string) =>
  html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
const draw = (body: RenderedReportBody) =>
  renderToStaticMarkup(createElement(RenderedBody, { body }));

/** Each form that can leave the company. */
function leaving(body: RenderedReport): string[] {
  const file = reportDocument(body);
  return [reportText(body), file.markdown, file.html, file.basename, JSON.stringify(reportEmail(body))];
}

describe("what leaves the company", () => {
  it("says the answer, the note, the two lists and the ask, in this order", () => {
    const layout = reportLayout(SENT);
    expect([layout.title, layout.scope]).toEqual(["Client update: Clinic fit-out", "Clinic fit-out"]);
    expect(layout.parts.map((p) => [p.head.lead, p.items, p.notes])).toEqual([
      [UPDATE.answer, [], []],
      ["A note from us", [], ["The plan is approved.", "The walls start on Monday."]],
      ["Done", ["Design: 9 Dec"], []],
      ["Coming next", ["Permit: Planned for 14 Dec, not done yet", "Opening: 15 Feb 2027"], []],
      ["What we need from you", [], ["Confirm the paint colours by Friday."]],
    ]);
  });

  it("holds no line of the author, no person and no key of the report", () => {
    for (const said of leaving(SENT)) {
      for (const hint of UPDATE.for_you) expect(said).not.toContain(hint);
      expect(said).not.toMatch(/at risk|moved|asha|example\.test|stakeholder|client_update|created_by/i);
    }
  });

  it("prints no other section, also when a body holds one", () => {
    const mixed = {
      ...BODY,
      sections: {
        client_update: UPDATE,
        load: { people: [{ assignee: "asha@example.test", open: 3 }], total_tasks: 3 },
      },
    } as unknown as RenderedReport;
    expect(leaving(mixed)).toEqual(leaving(SENT));
    expect(draw(mixed as unknown as RenderedReportBody)).toBe(draw(BODY));
  });

  it("is never sent", async () => {
    const send = vi.fn();
    const env = { PROJECT_REPORT_EMAIL_ENABLED: "true" } as never;
    await expect(sendReportEmail(send, { to: "a@example.test", rendered: SENT, env })).rejects.toThrow(
      "A client update is never sent by Metorite.",
    );
    expect(send).not.toHaveBeenCalled();
  });
});

describe("the page", () => {
  const html = draw(BODY);
  const [page, aside] = html.split("<aside");

  it("shows each line that leaves, and the lines of the author outside the page", () => {
    const shown = words(page);
    const layout = reportLayout(SENT);
    for (const part of layout.parts) {
      for (const line of [part.head.lead, ...part.items, ...part.notes]) expect(shown).toContain(line);
    }
    expect(shown).toContain("Copy text");
    expect(words(aside)).toContain("For you only. The client does not get this.");
    for (const hint of UPDATE.for_you) {
      expect(shown).not.toContain(hint);
      expect(words(aside)).toContain(hint);
    }
  });

  it("makes the file from the page on the screen, with no new render", async () => {
    const save = vi.fn();
    await downloadReportFile("r", "md", { ...fileDeps(SENT), save });
    expect(await (save.mock.calls[0][0] as Blob).text()).toBe(reportDocument(SENT).markdown);
    const view = readFileSync(resolve(process.cwd(), "src/app/projects/components/ReportsView.tsx"), "utf-8");
    expect(view).toContain("shown={body.sections.client_update ? body : undefined}");
  });

  it("gives no copy while the page waits for the last words", () => {
    const button = (updating: boolean) =>
      renderToStaticMarkup(createElement(RenderedBody, { body: BODY, updating })).match(
        /<button[^>]*>(?:(?!<\/button>).)*Copy text/,
      )![0];
    expect(button(true)).toMatch(/ disabled=""/);
    expect(button(false)).not.toMatch(/ disabled=""/);
  });

  it("says why an update is empty, and still has the page", () => {
    const none = { rows: [], lines: [] };
    const empty: RenderedReportBody = {
      ...BODY,
      sections: {
        client_update: {
          project: "", answer: "", done: none, next: none, note: "", ask: "",
          for_you: ["This project has no milestone yet."],
        },
      },
    };
    const said = words(draw(empty));
    expect(said).toContain("There is nothing to show yet.");
    expect(said).toContain("This project has no milestone yet.");
    for (const said of leaving(empty as unknown as RenderedReport)) {
      expect(said).not.toContain("no milestone");
      expect(said).not.toMatch(/ · (\n|<)/);
    }
  });
});

describe("the builder", () => {
  const template = (key: string, sections: string[]): ReportTemplate =>
    ({
      key, name: key, question: "?", scope_kinds: ["project"], available: true, sections,
      weeks: 2, skip_current_week: false,
    }) as ReportTemplate;
  const client = template("stakeholder_update", [CLIENT_UPDATE]);

  it("sends the texts of a person only with the client update", () => {
    const state = { ...builderStateFromTemplate(client)!, clientNote: " Hello \n", clientAsk: "  " };
    expect(configFor(state)).toMatchObject({ sections: [CLIENT_UPDATE], client_note: "Hello" });
    expect(configFor(state)).not.toHaveProperty("client_ask");
    expect(periodKey(state)).toBe("last_2_weeks");
    const other = { ...newBuilderState(), clientNote: "Hello" };
    expect(configFor(other)).not.toHaveProperty("client_note");
  });

  it("keeps the texts through another question, and through an edit", () => {
    const typed = { ...builderStateFromTemplate(client)!, clientNote: "Hello", clientAsk: "Sign" };
    const there = withQuestion(typed, template("project_status", ["milestones"]));
    const back = withQuestion(there, client);
    expect([back.clientNote, back.clientAsk]).toEqual(["Hello", "Sign"]);
    const opened = builderStateFrom(BODY.report as unknown as ReportRow);
    expect(configFor(opened)).toEqual(BODY.report.config);
  });

  it("knows when words of a person are not saved", () => {
    const saved = { clientNote: "Hello", clientAsk: "" };
    expect(clientWordsChanged({ clientNote: "Hello ", clientAsk: "" }, saved)).toBe(false);
    expect(clientWordsChanged({ clientNote: "Hello you", clientAsk: "" }, saved)).toBe(true);
    expect(clientWordsChanged({ clientNote: "Hello", clientAsk: "Sign" }, saved)).toBe(true);
  });

  it("offers no tile, because the update stands alone", () => {
    const keys = sectionGroups(true, true).flatMap((g) => g.sections.map((s) => s.key));
    expect(keys).not.toContain(CLIENT_UPDATE);
  });
});
