// A failed form answer (tasks 5568 and 5567): "Try again", the failed answers only, and the banners of FX-7 to FX-11.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi, afterEach } from "vitest";

import { createFormsStub, OWNERS, seedForms, TARGETS, PIPELINES, LEAD_PIPELINES } from "../../lib/forms/__fixtures__/formsStub";
import { bannerText, formBanners } from "../../lib/forms/formBanners";
import { getFormsApi } from "../../lib/forms/formsApi";
import { codeOfError, formsErrorMessage } from "../../lib/forms/formsErrors";
import { retryOn } from "../../lib/forms/formsFlag";
import { isDayOld, retryWords } from "../../lib/forms/resultsModel";
import type { Form, FormsLists, Submission } from "../../lib/forms/types";
import { closeForm, openForm, parseView, selectFormTab, serializeView } from "../../lib/urlState";
import FormBanners from "./FormBanners";
import { FAILED_LINE, FAILED_ONLY, NO_FAILED, OLD_DEAL_WORDS, ResultsView, RESULTS_EMPTY } from "./ResultsTab";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const noop = () => {};
const live = seedForms().find((f) => f.id === "form-live")!;
const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const answer = (id: string, outcome: string): Submission => ({
  id, outcome, created_at: "2026-12-11T09:00:00Z", tag: null, utm: null, record: null, page_url: null,
  answers: { f1: "Rohan Das", f2: "rohan@example.com", f3: "Forty chairs" },
});
const view = (items: Submission[], over = {}) =>
  html(createElement(ResultsView, { fields: live.fields, items, counts: null, error: null, hasMore: false, loadingMore: false, onMore: noop, onRetry: noop, onShare: noop, ...over }));
const texts = (form: Partial<Form>, over: Partial<FormsLists> = {}) => formBanners({ ...live, ...form }, { ...lists, ...over }).map((b) => bannerText(b, true));

afterEach(() => vi.unstubAllGlobals());

describe("Try again", () => {
  const rows = [answer("s1", "failed"), answer("s2", "created"), answer("s3", "retrying"), answer("s4", "needs_fix")];
  it("is on a failed answer only, for a member who may", () => {
    const out = view(rows, { onTryAgain: async () => null });
    expect(out.split("data-forms-failed=").length - 1).toBe(1);
    expect(out).toContain('aria-label="Try again: Rohan Das"');
    expect(out).toContain(FAILED_LINE);
  });
  it("is absent for each other member", () => {
    expect(view(rows)).not.toContain("Try again");
  });
  it("says what it did", () => {
    const lead = { kind: "lead", id: "l1" };
    expect(retryWords({ outcome: "created", record: lead })).toEqual({ worked: true, text: "It worked. Your CRM has a new lead." });
    expect(retryWords({ outcome: "linked", record: lead }).text).toContain("a lead that you already have");
    expect(retryWords({ outcome: "failed", record: null }).worked).toBe(false);
    expect(retryWords({ outcome: "needs_fix", record: null }).text).toBe("It made no record. It needs a fix.");
  });
  it("runs through the route, and a second press gets plain words", async () => {
    const stub = createFormsStub({ canRetry: true, submissions: { "form-live": [answer("s1", "failed"), answer("s2", "created")] } });
    vi.stubGlobal("fetch", stub.fetch);
    const api = getFormsApi();
    const page = await api.submissions("form-live", null, true);
    expect(page.items.map((i) => i.id)).toEqual(["s1"]);
    expect([page.can_retry, page.counts?.total]).toEqual([true, 2]);
    expect((await api.retrySubmission("form-live", "s1")).outcome).toBe("created");
    const e = await api.retrySubmission("form-live", "s1").catch((x: unknown) => x);
    expect(codeOfError(e)).toBe("not_failed");
    expect(formsErrorMessage(e)).toBe("This answer did not fail, or it is being tried now.");
  });
});

describe("an old answer of a Deal form", () => {
  it("asks first, after 24 hours and for a Deal form alone", () => {
    const now = Date.parse("2026-12-12T09:00:01Z");
    expect([isDayOld("2026-12-11T09:00:00Z", now), isDayOld("2026-12-11T10:00:00Z", now)]).toEqual([true, false]);
    const src = readFileSync(join(__dirname, "ResultsTab.tsx"), "utf8");
    expect(src).toContain("makesDeal && isDayOld(item.created_at) ? setAsking(true) : run()");
    expect(src).toContain('makesDeal={form.target === "deal"}');
    expect(OLD_DEAL_WORDS).toBe("This makes a new deal. Check that nobody made one by hand.");
  });
});

describe("the failed answers only", () => {
  // The suite draws no effects, so these two wires are read in the source.
  it("gives the button to a member who may, and asks the server for the failed answers", () => {
    const src = readFileSync(join(__dirname, "ResultsTab.tsx"), "utf8");
    expect(src).toContain("onTryAgain={current?.canRetry ? tryAgain : undefined}");
    expect(src.match(/submissions\(form\.id, (null|current\.next), failedOnly, since\)/g)).toHaveLength(2);
  });
  it("opens the newest one, and offers each answer", () => {
    const out = view([answer("s1", "failed"), answer("s2", "failed")], { failedOnly: true, onAll: noop });
    expect(out).toContain(FAILED_ONLY);
    expect(out).toContain("Show all answers");
    const counts = { total: 4, by_tag: [] };
    expect(view([answer("s1", "failed"), answer("s2", "failed")], { failedOnly: true, counts })).toContain("2 of 4 answers");
    expect(view([answer("s1", "failed")], { failedOnly: true, counts, hasMore: true })).not.toContain("of 4");
    expect(out.split("Forty chairs").length - 1).toBe(1);
  });
  it("says so when none failed", () => {
    const out = view([], { failedOnly: true, onAll: noop });
    expect(out).toContain(NO_FAILED);
    expect(out).not.toContain(RESULTS_EMPTY);
  });
  it("is in the address of the Results tab alone", () => {
    const href = "tab=forms&form=f1&ftab=results&answers=failed";
    const v = parseView(new URLSearchParams(href));
    expect(v.failedAnswers).toBe(true);
    expect(new URLSearchParams(serializeView(v).replace(/^\?/, "")).get("answers")).toBe("failed");
    expect(parseView(new URLSearchParams("tab=forms&form=f1&ftab=embed&answers=failed")).failedAnswers).toBe(false);
    expect(parseView(new URLSearchParams("tab=leads&answers=failed")).failedAnswers).toBe(false);
    for (const next of [selectFormTab(v, "results"), closeForm(v), openForm(v, "f2", "results")]) expect(next.failedAnswers).toBe(false);
  });
});

describe("the banners of a form in use", () => {
  const map = (field_key: string) => ({ target_id: "lead", field_key });
  it("has none for a healthy form, a draft and a closed form", () => {
    for (const f of seedForms()) expect(formBanners(f, lists)).toEqual([]);
    const gone = { fields: [{ ...live.fields[0], maps_to: map("custom.gone") }] };
    expect(texts({ ...gone, status: "draft" })).toEqual([]);
    expect(texts({ ...gone, status: "closed" })).toEqual([]);
    expect(html(createElement(FormBanners, { form: live, lists, canFix: true, onFix: noop }))).toBe("");
  });
  it("FX-7: a CRM field that is gone, on a live and on a paused form", () => {
    const fields = [...live.fields, { ...live.fields[0], key: "x", maps_to: map("custom.gone") }];
    for (const status of ["live", "paused"] as const) expect(texts({ fields, status })).toEqual([`The question "${live.fields[0].label}" saves to a CRM field that is gone. Pick another field for it.`]);
    const two = [...fields, { ...live.fields[0], key: "y", label: "Budget", maps_to: map("custom.gone2") }];
    expect(texts({ fields: two })).toEqual([`The questions "${live.fields[0].label}" and "Budget" save to CRM fields that are gone. Pick another field for each.`]);
  });
  it("links an admin to the part, and sends each other member to an admin", () => {
    const form = { ...live, lead_pipeline_id: "old" };
    const draw = (canFix: boolean) => html(createElement(FormBanners, { form, lists, canFix, onFix: noop }));
    expect(draw(true)).toMatch(/The pipeline for new leads is gone\. <button[^>]*underline[^>]*title="Go to where answers go"[^>]*>Pick one\.<\/button>/);
    const two = html(createElement(FormBanners, { form: { ...form, owner_rule: { kind: "member", email: "x@example.com" } }, lists, canFix: true, onFix: noop }));
    expect(two).toContain("1 more");
    expect(two).toContain("hidden @lg:flex");
    expect(draw(true)).not.toContain("hidden @lg:flex");
    expect(draw(false)).toContain("The pipeline for new leads is gone. Ask a CRM admin.");
    expect(draw(false)).not.toContain("<button");
    expect(draw(true) + draw(false)).not.toMatch(/mapping/i);
  });
  it("acts once for each press (the wires, read in the source)", () => {
    const editor = readFileSync(join(__dirname, "FormEditor.tsx"), "utf8");
    expect(editor).toMatch(/setMobilePreview\(false\);\s+setPick\(null\);\s+const home/);
    expect(editor).toMatch(/part\.scrollIntoView\(\{ block: "start" \}\);\s+onFixed\?\.\(\);/);
    const section = readFileSync(join(__dirname, "FormsSection.tsx"), "utf8");
    expect(section).toContain("onFixed={() => setFixPart(null)}");
    expect(section).toContain("useEffect(() => setFixPart(null), [view.form]);");
  });
  it("a rule whose pipeline is gone (WF-2b)", () => {
    const pick = { ...live.fields[0], key: "pick", label: "Product", type: "select" as const, options: ["Chairs", "Tables"], maps_to: null };
    const routing = { field_key: "pick", rules: [{ choice: "Chairs", pipeline_id: "old", stage_id: null, owner_rule: null }] };
    expect(texts({ fields: [...live.fields, pick], routing })).toEqual(['The rule for "Chairs" does not work any more. Pick again.']);
    expect(texts({ routing })).toEqual(["The question that picks the pipeline does not work any more. Pick again."]);
  });
  it("FX-8: a CRM field that became required", () => {
    const targets = TARGETS.map((t) => (t.target_id === "lead" ? { ...t, fields: t.fields.map((x) => (x.field_key === "phone" ? { ...x, required: true } : x)) } : t));
    expect(texts({}, { targets })).toEqual(["The CRM now needs \"Lead phone\", and no required question asks for it. Add one."]);
  });
  it("FX-9: a stage or a pipeline that is gone", () => {
    const deal = { target: "deal", fields: [], deal_pipeline_id: "pl-sales", deal_stage_id: "st-new" };
    const targets = TARGETS.map((t) => ({ ...t, fields: t.fields.map((x) => ({ ...x, required: false })) }));
    expect(texts(deal, { targets })).toEqual([]);
    const won = [{ ...PIPELINES[0], id: "pl-sales", stages: [{ ...PIPELINES[0].stages[0], id: "st-new", type: "won" as const }] }];
    expect(texts(deal, { targets, pipelines: won })).toEqual(["New deals start in a won or lost stage. Pick an open stage."]);
    expect(texts({ ...deal, deal_stage_id: "old" }, { targets })).toEqual(["The stage for new deals is gone. Pick one."]);
    expect(texts({ ...deal, deal_pipeline_id: "old" }, { targets })).toEqual(["The pipeline for new deals is gone. Pick one."]);
    expect(texts({ lead_pipeline_id: "old" })).toEqual(["The pipeline for new leads is gone. Pick one."]);
  });
  it("FX-10 and FX-11: an owner who left, and who gets the leads now", () => {
    const left = { kind: "member" as const, email: "gone@example.com" };
    expect(texts({ owner_rule: left })).toEqual(["The owner of this form left. New leads go to Asha Rao. Pick another owner."]);
    expect(texts({ owner_rule: left, created_by: "GONE@example.com" })).toEqual(["The owner of this form left. New leads go to a CRM admin. Pick another owner."]);
    expect(texts({ owner_rule: { kind: "round_robin", emails: ["gone@example.com", "x@example.com"] } })).toEqual(["Each owner of this form left. New leads go to Asha Rao. Pick another owner."]);
    expect(texts({ owner_rule: { kind: "round_robin", emails: ["gone@example.com", "DEV@example.com"] } })).toEqual([]);
  });
  it("a module that is gone", () => {
    expect(texts({ target: "m_000000000001", fields: [] })).toEqual(["The module that this form sends answers to is gone. Pick another place."]);
  });
  it("shows behind `form_retry` alone", () => {
    expect([retryOn({ form_retry: true } as never), retryOn({ forms: true } as never), retryOn(null)]).toEqual([true, false, false]);
  });
});
