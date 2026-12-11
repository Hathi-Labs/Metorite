import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { draftChanges } from "../../lib/forms/drafts";
import type { Form, FormsLists, FormSummary } from "../../lib/forms/types";
import DraftBar, { ASK_TO_UPDATE, ChangeList, ClashList, stateWords, WAITING } from "./DraftBar";
import FormEditor from "./FormEditor";
import FormsList, { PENDING_LINE } from "./FormsList";

const html = renderToStaticMarkup;
const noop = () => {};
const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const live = (): Form => seedForms()[0];
const waits = (status: Form["status"] = "live"): Form => ({ ...live(), status, pending: { name: "Talk to us" }, pending_by: OWNERS[0].email, pending_at: "2026-12-11T08:35:00Z" });
const editor = { lists, tab: "edit" as const, onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onReload: vi.fn(), onRotate: vi.fn(), onBack: noop };
const draw = (form: Form, over: object = {}) => html(createElement(FormEditor, { ...editor, form, drafts: true, onSaveDraft: vi.fn(), ...over }));
const header = (out: string) => out.slice(out.indexOf("data-forms-status"), out.indexOf("</header>"));
const has = (out: string, word: string) => header(out).includes(`${word}</`);

describe("a live form with changes that are not published", () => {
  it.each([false, true])("says so, with Update, Discard and History (steps %s)", (studio) => {
    const out = draw(waits(), { studio });
    expect(out).toContain("Live, with changes not published");
    expect(out).toContain(WAITING);
    expect(out).toContain("Saved by Asha Rao");
    expect(out).toContain("Discard changes");
    expect(["Update", "Pause", "Close", "History"].map((w) => has(out, w))).toEqual([true, true, true, true]);
    // The editor shows the change, and one button of it is the main one.
    expect(out).toContain('value="Talk to us"');
    expect(header(out).match(/>Update</g)).toHaveLength(1);
  });
  it("shows no Update with nothing to update, and History stays", () => {
    const out = draw({ ...live(), pending: null });
    expect([has(out, "Update"), has(out, "History"), out.includes("data-forms-draft")]).toEqual([false, true, false]);
  });
  it("keeps Resume on a paused form, beside Update", () => {
    for (const studio of [false, true]) {
      const out = draw(waits("paused"), { studio });
      expect([has(out, "Update"), header(out).match(/>Resume</g)?.length]).toEqual([true, 1]);
      expect(out).toContain(stateWords("paused"));
    }
  });
  it("shows no Update and no Discard to a member who may not, and says who can", () => {
    const out = draw(waits(), { canUpdate: false });
    expect([has(out, "Update"), out.includes("Discard changes"), out.includes(ASK_TO_UPDATE), has(out, "History")]).toEqual([false, false, true, true]);
    expect(draw(waits())).not.toContain(ASK_TO_UPDATE);
  });
  it("calls the footer button Undo edits, beside Discard changes", () => {
    expect(draw(waits())).toMatch(/>Undo edits</);
    expect(draw(waits(), { drafts: false })).toMatch(/>Discard</);
  });
  it("shows the live values of a form whose draft stays while the flag is off", () => {
    expect(draw(waits(), { drafts: false })).not.toContain('value="Talk to us"');
  });
  it("leaves a draft form and a closed form as they are", () => {
    for (const status of ["draft", "closed"] as const) {
      const out = draw({ ...live(), status, pending: null });
      expect([has(out, "Update"), out.includes("data-forms-draft"), has(out, "History")]).toEqual([false, false, status === "closed"]);
    }
  });
  it("draws the same bytes with the flag off", () => {
    for (const studio of [false, true])
      for (const form of seedForms()) {
        expect(draw(form, { drafts: false, studio })).toBe(html(createElement(FormEditor, { ...editor, form, studio })));
        expect(draw(form, { drafts: false, studio })).not.toMatch(/History|>Update<|not published|data-forms-draft/);
      }
  });
});

describe("the bar, the changes and a clash", () => {
  it("says what a Go back did", () => {
    const out = html(createElement(DraftBar, { form: waits(), lists, dirty: false, busy: false, notice: ["1 picture of it is gone."], onDiscard: noop }));
    expect(out).toContain("1 picture of it is gone.");
  });
  it("draws the words of a form as text", () => {
    const changes = draftChanges({ ...waits(), pending: { name: "<img src=x onerror=1>" } }, lists);
    const out = html(createElement(ChangeList, { changes, label: "What Update changes" }));
    expect(out).toContain("&lt;img");
    expect(out).not.toContain("<img");
  });
  it("offers the live value and the change, for each part", () => {
    const out = html(createElement(ClashList, { changes: draftChanges(waits(), lists), busy: false, onKeepLive: noop, onUseMine: noop }));
    expect(out).toContain("Keep the live value of Form name");
    expect(out).toContain("Use my change of Form name");
    expect(out).toContain("becomes “Talk to us”");
  });
});

describe("the list of forms", () => {
  const row = (has_pending?: boolean): FormSummary => ({ id: "f", name: "Contact", target: "lead", status: "live", submissions_7d: 1, updated_at: "2026-11-28T09:30:00Z", ...(has_pending === undefined ? {} : { has_pending }) });
  const table = (r: FormSummary) => html(createElement(FormsList, { forms: [r], targets: TARGETS, loading: false, error: null, onRetry: noop, onNew: noop, onAction: noop }));
  it("marks a form with changes that are not published, and no other", () => {
    expect(table(row(true))).toContain(PENDING_LINE);
    expect(table(row(false))).toBe(table(row()));
    expect(table(row())).not.toContain(PENDING_LINE);
  });
});
