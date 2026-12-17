// The history of one web form (task 5671): the versions, and who changed the form, in one dialog.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { listChanges } from "../../lib/api";
import type { ChangeRow } from "../../lib/changeHistory";
import { isVersion } from "../../lib/forms/drafts";
import type { Form } from "../../lib/forms/types";
import { ChangeHistoryView } from "../ChangeHistory";
import FormEditor from "./FormEditor";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");
const noop = () => {};
const live = (): Form => seedForms()[0];
const lists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const hasButton = (form: Form, over: object) => {
  const out = renderToStaticMarkup(
    createElement(FormEditor, { lists, tab: "edit", onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onReload: vi.fn(), onRotate: vi.fn(), onBack: noop, form, ...over }),
  );
  return out.slice(0, out.indexOf("</header>")).includes("History</");
};

const row = (over: Partial<ChangeRow> = {}): ChangeRow => ({
  id: "r1", at: "2026-12-10T09:30:00.123456+00:00", actor_email: "asha@x.test", actor_name: "Asha Rao", via: "ui",
  ladder_level: "company", area: "form", area_label: "Web form", action: "change", entity_id: "f1",
  summary: "Paused the form", reversible: false, ...over,
});
const draw = (rows: ChangeRow[], total = rows.length, hide?: (r: ChangeRow) => boolean) =>
  renderToStaticMarkup(
    createElement(ChangeHistoryView, {
      data: { rows, total }, loading: false, error: null, onRetry: noop, onMore: noop,
      shown: { title: "Other changes", note: "n", empty: "No other change yet.", screen: "Form editor", hide },
    }),
  );

afterEach(() => vi.unstubAllGlobals());

describe("the History button", () => {
  it("shows for an admin of the form studio, on a draft form too", () => {
    expect(hasButton({ ...live(), status: "draft" }, { changeLog: true })).toBe(true);
    expect(hasButton({ ...live(), status: "draft" }, {})).toBe(false);
    // A member, or an org off the form studio, keeps the versions only.
    expect(hasButton(live(), { drafts: true })).toBe(true);
    expect(hasButton(live(), {})).toBe(false);
    expect(read("./FormsSection.tsx")).toContain("changeLog={studio && admin}");
  });
  it("opens the one dialog, and a member sees no changes in it", () => {
    expect(read("./FormEditor.tsx")).toContain('versions={drafts && saved.status !== "draft"} changes={changeLog}');
    const panel = read("./HistoryPanel.tsx");
    expect(panel).toContain("{versions && changes ? (");
    expect(panel).toContain("if (!versions) return;");
    // The one list of the Change history, and no second one.
    expect(panel).toContain("<ChangesOfOne");
    expect(panel).toContain('of={{ area: "form", entity: form.id }}');
  });
});

describe("the changes of one form", () => {
  it("asks for the rows of that form only", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      asked.push(url);
      return new Response(JSON.stringify({ rows: [], total: 0 }), { headers: { "content-type": "application/json" } });
    });
    await listChanges(2, { area: "form", entity: "f 1" });
    await listChanges(1);
    expect(asked[0]).toMatch(/change-history\?page=2&page_size=50&area=form&entity=f%201$/);
    expect(asked[1]).toMatch(/change-history\?page=1&page_size=50$/);
  });
  it("says who, where and what, with no badge that each row would hold", () => {
    const html = draw([row(), row({ id: "r2", via: "chat" })]);
    expect(html).toContain("Asha Rao · Form editor");
    expect(html).toContain("Asha Rao · Chat");
    expect(html).not.toMatch(/Cannot be undone|CRM settings|Web form/);
  });
  it("leaves an Update to the versions, and counts right", () => {
    const at = "2026-12-10T09:30:00.123456Z";
    expect(isVersion(row(), [{ at }])).toBe(true);
    expect(isVersion(row({ action: "create" }), [{ at }])).toBe(false);
    expect(isVersion(row({ at: "2026-12-10T09:31:00Z" }), [{ at }])).toBe(false);
    const hide = (r: ChangeRow) => r.id === "r2";
    const html = draw([row(), row({ id: "r2", summary: "Changed the form" })], 2, hide);
    expect(html).toContain("Paused the form");
    expect(html).not.toMatch(/Changed the form|newest of/);
    expect(draw([row(), row({ id: "r2" })], 9, hide)).toContain("Showing the 1 newest of 8 changes.");
    expect(draw([row({ id: "r2" })], 1, hide)).toContain("No other change yet.");
    // More pages can hold a row to show, so the list never says that there is none.
    expect(draw([row({ id: "r2" })], 60, hide)).toContain("Show more");
  });
});
