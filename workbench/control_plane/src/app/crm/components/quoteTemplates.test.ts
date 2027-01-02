/**
 * The quote templates in Settings (CRX 10j-5, task 7565): the words, the section, and the card.
 * Spec: `project-docs/specs/crm_complete.md` §16, "The templates".
 */
import { beforeEach, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (real) => ({ ...(await real<object>()), call: vi.fn() }));

import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";

import { call, CrmError } from "../lib/api";
import * as qt from "../lib/quoteTemplates";
import { visibleSections } from "../lib/settingsSections";

const PLAN: qt.Template = { id: "t1", name: "Usual", item_count: 1, optional_count: 0, validity_days: null, updated_at: "S1" };
const QUOTE = { id: "q1", updated_at: "T1" };
const went = () => vi.mocked(call).mock.calls.at(-1)!;

beforeEach(() => vi.mocked(call).mockReset().mockResolvedValue(undefined));

it("the section shows to an admin with the quotes on, and in Mirror only while a template is left to delete", () => {
  const has = (ctx: Partial<Parameters<typeof visibleSections>[0]>) =>
    visibleSections({ isAdmin: true, mode: "native", quotes: true, ...ctx }).some((s) => s.id === "quote-templates");
  expect([has({}), has({ quotes: false }), has({ quotes: undefined }), has({ isAdmin: false }), has({ mode: "mirror" }), has({ mode: "mirror", quotes: undefined, templatesLeft: true })]).toEqual([true, false, false, false, false, true]);
});

it.each([
  ["2027-03-10", 0, "Valid on its own date only"], ["2027-03-11", 1, "Valid for 1 day"], ["2028-03-09", 365, "Valid for 365 days"],
  ["2028-03-10", null, "The usual days of your company"], [null, null, "The usual days of your company"],
])("a quote until %s gives %s days", (valid_until, days, words) => {
  expect(qt.daysOf({ quote_date: "2027-03-10", valid_until })).toBe(days);
  expect(qt.daysText(days)).toBe(words);
});

it("counts in words", () => {
  expect(qt.templateLine(PLAN)).toBe("1 product · The usual days of your company");
  expect(qt.templateLine({ item_count: 3, optional_count: 1, validity_days: 30 })).toBe("3 products, 1 optional · Valid for 30 days");
});

it("each change carries the version that the admin saw, and no line", async () => {
  await qt.renameTemplate(PLAN, "New");
  expect([went()[0], went()[1]!.method, JSON.parse(String(went()[1]!.body))]).toEqual(["/quote-templates/t1", "PATCH", { updated_at: "S1", name: "New" }]);
  await qt.replaceTemplate(PLAN, { ...QUOTE, lines: [] } as never);
  expect(JSON.parse(String(went()[1]!.body))).toEqual({ updated_at: "S1", quote: QUOTE });
});

it("says why a write failed, and sends nothing after the account left", async () => {
  expect(await qt.tried(async () => 1)).toBeNull();
  expect(await qt.tried(() => Promise.reject(new CrmError("Taken.", 409, "template_name_taken")))).toBe("Taken.");
  expect(await qt.tried(() => Promise.reject(new TypeError("Failed to fetch")))).toBe(qt.TEMPLATE_UNSURE);
  leaveAccount();
  const write = vi.fn();
  expect(await qt.tried(write)).toBe(qt.TEMPLATE_LEFT);
  expect(write).not.toHaveBeenCalled();
  resetAccountLeft();
});
