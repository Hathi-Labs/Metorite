// The Results tab, the Share picker, the test dialog and the lead pipeline picker
// (CRM-M10-UX-2, UX-4 UI half, UX-5 text half, tasks 5012, 5015, 5892).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CrmError } from "../../lib/api";
import { createFormsStub, LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { getFormsApi } from "../../lib/forms/formsApi";
import { CHOICES, PLATFORMS, shareText, UNKNOWN_ID } from "../../lib/forms/platforms";
import { answerRows, outcomeLabel, pageText, rangeNote, recordLink, RESULT_RANGES, sinceOf, testWords, whoOf } from "../../lib/forms/resultsModel";
import type { FormEmbed, FormTestResult, FormsLists, Submission } from "../../lib/forms/types";
import { FORM_RANGES, openForm, parseView, selectFormRange, selectFormTab, serializeView, type FormRange } from "../../lib/urlState";
import LeadPipelinePicker, { NO_LEAD_PIPELINES, PLACE_LOCKED } from "./LeadPipelinePicker";
import { ResultRow, ResultsView, RESULTS_EMPTY } from "./ResultsTab";
import SharePicker, { SHARE_QUESTION } from "./SharePicker";
import { bodyOf, testErrorWords } from "./TestDialog";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const noop = () => {};
const form = seedForms().find((f) => f.id === "form-live")!;
const embed: FormEmbed = JSON.parse(createFormsStub().handle("GET", "/api/crm/forms/form-live/embed").body);

const item = (over: Partial<Submission> = {}): Submission => ({
  id: "s1",
  created_at: "2026-12-09T10:30:00Z",
  outcome: "created",
  tag: "poster",
  utm: null,
  record: { kind: "lead", id: "11111111-1111-1111-1111-111111111111" },
  page_url: "https://www.shop.example/contact",
  answers: { f1: "Rohan Das", f2: "rohan@example.com", f3: "", gone: "old answer" },
  ...over,
});

const view = (items: Submission[] | null, over = {}) =>
  html(createElement(ResultsView, { fields: form.fields, items, counts: null, error: null, hasMore: false, loadingMore: false, onMore: noop, onRetry: noop, onShare: noop, ...over }));

afterEach(() => vi.unstubAllGlobals());

describe("the Results model", () => {
  it("says each real outcome in plain words", () => {
    expect(["created", "linked", "duplicate", "retrying", "failed", "needs_fix", "spam", "new_thing"].map(outcomeLabel)).toEqual([
      "Created", "Linked to existing", "Duplicate", "Retrying", "Failed", "Needs a fix", "Blocked as spam", "Other",
    ]);
  });
  it("names the sender from the mapped name, then the email, then a plain line", () => {
    expect(whoOf(form.fields, { f1: "Rohan Das", f2: "r@example.com" })).toBe("Rohan Das");
    expect(whoOf(form.fields, { f2: "r@example.com" })).toBe("r@example.com");
    expect(whoOf(form.fields, {})).toBe("No name given");
  });
  it("shows an answer of a question that left the form as Removed", () => {
    const rows = answerRows(form.fields, { f1: "A", gone: "B" });
    expect(rows.map((r) => [r.label, r.value, r.removed])).toEqual([["Your name", "A", false], ["Removed", "B", true]]);
  });
  it("links a lead, a deal and a contact, and no other kind", () => {
    expect(recordLink({ kind: "deal", id: "d1" })?.href).toBe("/crm?tab=deals&deal=d1");
    expect(recordLink({ kind: "contact", id: "c1" })?.label).toBe("Open contact");
    expect(recordLink({ kind: "weird", id: "x" })).toBeNull();
    expect(recordLink(null)).toBeNull();
  });
  it("shows a page address without its scheme", () => {
    expect(pageText("https://www.shop.example/contact")).toBe("www.shop.example/contact");
    expect(pageText(null)).toBe("");
  });
});

describe("ResultsView", () => {
  it("draws a row with who, status, source, page and a link to the record", () => {
    const out = view([item()]);
    for (const w of ["Rohan Das", "Created", "Source: poster", "Page: www.shop.example/contact", "Open lead", 'href="/crm?tab=leads&amp;lead=11111111-1111-1111-1111-111111111111"']) {
      expect(out).toContain(w);
    }
  });
  it("shows the counts of the whole form from the route, and none when the route gives none", () => {
    const counts = { total: 128, by_tag: [{ tag: "poster", count: 90 }, { tag: null, count: 38 }] };
    const out = view([item()], { counts });
    expect(out).toContain("128 answers");
    expect(out).toContain("poster: <span");
    expect(out).toContain("No tag: ");
    expect(view([item()])).not.toContain("answers</span>");
  });
  it("shows deals and won for the form and for each source when the route sends them (WF-5a)", () => {
    const counts = {
      total: 128,
      deals: 12,
      won: 1,
      by_tag: [
        { tag: "poster", count: 90, deals: 9, won: 1 },
        { tag: null, count: 38, deals: 1, won: 0 },
      ],
    };
    const out = view([item()], { counts });
    expect(out).toContain("12 deals, 1 won");
    expect(out).toContain("</span> answers<span>, 9 deals, 1 won</span>");
    expect(out).toContain("flex-col");
    expect(out).toContain("<span>, 1 deal, 0 won</span>");
    expect(out).toContain("Answers and deals for each source tag");
  });
  it("draws no deal text when the route sends no deal counts", () => {
    const out = view([item()], { counts: { total: 3, by_tag: [{ tag: "poster", count: 3 }] } });
    expect(out).not.toContain("deal");
    expect(out).not.toContain("won");
  });
  it("opens a row to every answer with its question", () => {
    const out = html(createElement(ResultRow, { item: item(), fields: form.fields, defaultOpen: true }));
    for (const w of ["Your name", "Rohan Das", "Work email", "rohan@example.com", "Removed", "old answer", "No answer"]) expect(out).toContain(w);
  });
  it("has an empty state with one action to go to Share", () => {
    const out = view([]);
    expect(out).toContain(RESULTS_EMPTY);
    expect(out).toContain("Go to Share");
  });
  it("shows Load more only when the route gave a cursor", () => {
    expect(view([item()], { hasMore: true })).toContain("Load more");
    expect(view([item()])).not.toContain("Load more");
  });
  it("shows a loading state, and a failure with Try again", () => {
    expect(view(null)).toContain("Loading the answers");
    const out = view(null, { error: "Down." });
    expect(out).toContain("Down.");
    expect(out).toContain("Try again");
  });
  it("draws visitor text as plain text, never as HTML", () => {
    const evil = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
    const out = html(
      createElement(ResultRow, {
        item: item({ answers: { f1: evil, f2: evil, gone: evil }, page_url: "javascript:alert(3)", tag: "poster" }),
        fields: form.fields,
        defaultOpen: true,
      }),
    );
    expect(out).not.toContain("<img");
    expect(out).not.toContain("<script");
    expect(out).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
    expect(out).not.toContain('href="javascript');
  });
});

describe("the submissions client against the stub", () => {
  it("pages by the cursor and reads counts of the whole form", async () => {
    const many = Array.from({ length: 5 }, (_, i) => item({ id: `s${i}`, tag: i < 3 ? "poster" : null }));
    const stub = createFormsStub({ pageSize: 2, submissions: { "form-live": many } });
    vi.stubGlobal("fetch", stub.fetch);
    const first = await getFormsApi().submissions("form-live");
    expect(first.items).toHaveLength(2);
    expect(first.counts?.total).toBe(5);
    expect(first.next_cursor).toBe("2");
    const second = await getFormsApi().submissions("form-live", first.next_cursor);
    expect(second.items.map((x) => x.id)).toEqual(["s2", "s3"]);
    expect(stub.calls.at(-1)?.path).toContain("detail=1&cursor=2");
  });
});

describe("the range of dates (task 6103)", () => {
  const counts = { total: 3, deals: 1, won: 1, by_tag: [{ tag: "poster", count: 3, deals: 1, won: 1 }] };
  it("starts at the first of its days, in UTC", () => {
    const at = new Date("2026-12-10T20:00:00Z"); // 11 December in India
    expect(["all", "7", "30", "90"].map((r) => sinceOf(r as FormRange, at))).toEqual(["", "2026-12-04", "2026-11-11", "2026-09-12"]);
    expect(rangeNote("7", at)).toBe("Since 4 Dec 2026, with days in UTC. A deal counts by the day of its answer, also when it was won later.");
    expect(rangeNote("all", at)).toBe("");
  });
  it("sends the range with each page, and nothing for all time", async () => {
    const stub = createFormsStub({ submissions: { "form-live": [item()] } });
    vi.stubGlobal("fetch", stub.fetch);
    await getFormsApi().submissions("form-live", null, false, "2026-12-04");
    expect(stub.calls.at(-1)?.path).toContain("detail=1&since=2026-12-04");
    await getFormsApi().submissions("form-live", "2", true, "2026-12-04");
    expect(stub.calls.at(-1)?.path).toContain("detail=1&failed=1&since=2026-12-04&cursor=2");
    await getFormsApi().submissions("form-live", null, false, "");
    expect(stub.calls.at(-1)?.path).not.toContain("since");
  });
  it("shows the choice and what it counts, only when the results are on", () => {
    const out = view([item()], { counts, range: "7", onRange: noop });
    expect(out).toContain("Last 7 days");
    expect(out).toContain("with days in UTC");
    expect(out).toContain("3 answers");
    expect(view([item()], { counts, range: "7" })).not.toContain("data-forms-range");
    expect(RESULT_RANGES.map((r) => r.value)).toEqual([...FORM_RANGES]);
  });
  it("keeps the choice while it loads, fails or finds nothing", () => {
    for (const items of [null, []]) expect(view(items, { range: "7", onRange: noop })).toContain("data-forms-range");
    expect(view(null, { range: "7", onRange: noop, error: "Down." })).toContain("data-forms-range");
    const none = view([], { range: "7", onRange: noop });
    expect(none).toContain("No answers in the last 7 days.");
    expect(none).toContain("Show all time");
    expect(none).not.toContain(RESULTS_EMPTY);
    expect(view([], { range: "all", onRange: noop })).toContain(RESULTS_EMPTY);
  });
  it("says the rule of a deal with a range only", () => {
    const rule = "A deal counts by the day of its answer";
    expect(view([item()], { counts, range: "7", onRange: noop })).toContain(rule);
    expect(view([item()], { counts, range: "all", onRange: noop })).not.toContain(rule);
  });
  it("holds its space until the first answers say whether there is a range", () => {
    const wait = view(null, { range: "all", rangePending: true });
    expect(wait).toContain("data-forms-range-pending");
    expect(view(null, { range: "all", onRange: noop, rangePending: true })).not.toContain("data-forms-range-pending");
    expect(view([item()], { range: "all" })).not.toContain("data-forms-range-pending");
  });
  it("holds together with the failed answers only", () => {
    const some = view([item({ outcome: "failed" })], { counts, range: "7", onRange: noop, failedOnly: true, onAll: noop });
    for (const words of ["Last 7 days", "1 of 3 answers", "Showing the failed answers only."]) expect(some).toContain(words);
    const none = view([], { range: "7", onRange: noop, failedOnly: true, onAll: noop });
    expect(none).toContain("No failed answers in the last 7 days.");
    expect(none).toContain("Show all time");
    const v = parseView("tab=forms&form=form-live&ftab=results&answers=failed&fdays=7");
    expect([v.failedAnswers, v.formRange]).toEqual([true, "7"]);
    expect(selectFormRange(v, "30").failedAnswers).toBe(true);
    expect(parseView(serializeView(v))).toMatchObject({ failedAnswers: true, formRange: "7" });
  });
  it("is in the link of the form, and goes when another form opens", () => {
    const v = parseView("tab=forms&form=form-live&ftab=results&fdays=30");
    expect(v.formRange).toBe("30");
    expect(serializeView(v)).toBe("tab=forms&form=form-live&ftab=results&fdays=30");
    expect(serializeView(selectFormRange(v, "all"))).toBe("tab=forms&form=form-live&ftab=results");
    expect(parseView("tab=forms&form=form-live&fdays=31").formRange).toBe("all");
    expect(parseView("tab=leads&fdays=30").formRange).toBe("all");
    expect(openForm(v, "form-draft").formRange).toBe("all");
    expect(selectFormTab(v, "edit").formRange).toBe("30");
  });
});

describe("the Share picker", () => {
  const out = (initial: string) => html(createElement(SharePicker, { formName: form.name, embed, initial }));
  it("asks the question and offers eight builders and I do not know", () => {
    expect(PLATFORMS).toHaveLength(8);
    expect(CHOICES.map((c) => c.label)).toEqual(["WordPress", "Wix", "Shopify", "Squarespace", "Webflow", "Framer", "Google Sites", "Plain HTML", "I do not know"]);
    expect(out("")).toContain(SHARE_QUESTION);
  });
  it("gives each builder the right code, four steps and its limit", () => {
    const wix = out("wix");
    expect(wix).toContain("iframe code");
    expect(wix).toContain("Wix blocks external scripts on some plans.");
    expect(out("google-sites")).toContain("Link");
    expect(out("google-sites")).not.toContain("Script code");
    for (const p of PLATFORMS) expect(p.steps).toHaveLength(4);
    expect(out("webflow")).toContain("Script code");
  });
  it("gives the steps for a web person when the person does not know", () => {
    const o = out(UNKNOWN_ID);
    expect(o).toContain("Send these steps");
    expect(o).toContain("Copy these steps");
  });
  it("builds the plain text to copy, with the code and the steps", () => {
    const text = shareText("shopify", form.name, embed);
    expect(text).toContain(embed.script_snippet);
    expect(text).toContain("1. ");
    expect(text).toContain("Checkout pages take no custom code.");
    const unknown = shareText(UNKNOWN_ID, form.name, embed);
    expect(unknown).toContain(embed.iframe_snippet);
    expect(unknown).toContain(embed.hosted_url);
  });
});

describe("the test dialog words", () => {
  const lists: Partial<FormsLists> = { pipelines: PIPELINES, owners: OWNERS, leadPipelines: LEAD_PIPELINES };
  const base: FormTestResult = { outcome: "created", record_kind: "deal", record: { values: { name: "Rohan" }, owner_email: "asha@example.com" }, task_to: "asha@example.com", consent: [], mail: null, mail_on: false, door: "open" };
  const deal = { target: "deal", deal_pipeline_id: "pl-sales", deal_stage_id: "st-new", lead_pipeline_id: null };
  it("says what a real answer would do and that nothing was saved", () => {
    const lines = testWords(base, deal, lists);
    expect(lines[0]).toBe("It would make a deal in Sales pipeline, at New enquiry, for Rohan.");
    expect(lines).toContain("It would give a task to Asha Rao.");
    expect(lines.at(-1)).toBe("Nothing was saved.");
  });
  it("covers a duplicate, a link with no record, needs_fix and a door that is not open", () => {
    expect(testWords({ ...base, outcome: "duplicate", record: null, task_to: null }, deal, lists).join(" ")).toContain("duplicate");
    expect(testWords({ ...base, outcome: "linked", record_kind: "lead", record: null, task_to: "match_owner" }, deal, lists).join(" ")).toContain("owner of the person it matched");
    expect(testWords({ ...base, outcome: "needs_fix" }, deal, lists).join(" ")).toContain("Fix the mapping");
    expect(testWords({ ...base, door: "draft" }, deal, lists).join(" ")).toContain("is a draft");
    expect(testWords({ ...base, mail_on: true }, deal, lists).join(" ")).toContain("The test sent none.");
  });
  it("names the lead pipeline of a lead", () => {
    const lead = { ...base, record_kind: "lead", record: { values: { lead_name: "Rohan" }, owner_email: null } };
    expect(testWords(lead, { ...deal, target: "lead", lead_pipeline_id: "lp-web" }, lists)[0]).toBe("It would make a lead in Web leads, for Rohan.");
  });
  it("sends only the questions with a value, and the marketing tick as true", () => {
    expect(bodyOf(form.fields, { f1: "Rohan", f2: "  ", f3: "" }, true)).toEqual({ fields: { f1: "Rohan" }, marketing: true });
    expect(bodyOf(form.fields, {}, false)).toEqual({ fields: {} });
  });
  it("says a refusal in plain words", () => {
    expect(testErrorWords(new CrmError("x", 403, "not_crm_admin")).line).toContain("Only a CRM admin");
    expect(testErrorWords(new CrmError("x", 429, "test_busy")).line).toContain("Try again in a moment");
    expect(testErrorWords(new CrmError("x", 503)).line).toContain("Nothing was kept");
  });
  it("posts the body to the test route of the stub, and a non admin gets 403", async () => {
    vi.stubGlobal("fetch", createFormsStub().fetch);
    const ok = await getFormsApi().test("form-live", { fields: { f1: "Rohan", f2: "r@example.com" } });
    expect(ok.outcome).toBe("created");
    vi.stubGlobal("fetch", createFormsStub({ admin: false }).fetch);
    await expect(getFormsApi().test("form-live", { fields: {} })).rejects.toMatchObject({ status: 403, code: "not_crm_admin" });
  });
});

describe("the lead pipeline picker", () => {
  const draw = (over = {}) => html(createElement(LeadPipelinePicker, { id: "p", pipelines: LEAD_PIPELINES, value: null, locked: false, onChange: noop, ...over }));
  it("offers the lead pipelines and No pipeline", () => {
    const out = draw();
    expect(out).toContain("Lead pipeline");
    expect(out).toContain("No pipeline");
  });
  it("shows one muted line with a link when the org has no lead pipeline", () => {
    const out = draw({ pipelines: [] });
    expect(out).toContain(NO_LEAD_PIPELINES);
    expect(out).toContain("/crm?tab=settings&amp;section=lead-statuses");
  });
  it("is off when the form is locked", () => {
    expect(draw({ locked: true })).toContain("disabled");
    expect(PLACE_LOCKED).toContain("closed");
  });
  it("reads the lead pipelines through the client, and a live form moves with the same token (WF-2a)", async () => {
    const stub = createFormsStub({ submissions: { "form-live": [item()] } });
    vi.stubGlobal("fetch", stub.fetch);
    const lists = await getFormsApi().lists();
    expect(lists.leadPipelines?.map((p) => p.id)).toEqual(["lp-web", "lp-fair"]);
    expect(TARGETS.length).toBeGreaterThan(0);
    const f = await getFormsApi().get("form-live");
    const moved = await getFormsApi().update(f.id, { ...f, lead_pipeline_id: "lp-web" }, f.version);
    expect([moved.lead_pipeline_id, moved.status, moved.token]).toEqual(["lp-web", "live", f.token]);
    vi.stubGlobal("fetch", createFormsStub({ admin: false }).fetch);
    await expect(getFormsApi().update(f.id, { ...f, lead_pipeline_id: "lp-web" }, 1)).rejects.toMatchObject({ status: 403, code: "not_crm_admin" });
    const closed = await getFormsApi().get("form-closed");
    vi.stubGlobal("fetch", createFormsStub().fetch);
    await expect(getFormsApi().update(closed.id, { ...closed, lead_pipeline_id: "lp-web" }, 1)).rejects.toMatchObject({ status: 409, code: "form_closed" });
  });
});

describe("the results tab address", () => {
  it("round trips ftab=results and still reads ftab=embed", () => {
    const v = parseView("tab=forms&form=form-live&ftab=results");
    expect(v.formTab).toBe("results");
    expect(serializeView(v)).toBe("tab=forms&form=form-live&ftab=results");
    expect(parseView("tab=forms&form=form-live&ftab=embed").formTab).toBe("embed");
  });
});
