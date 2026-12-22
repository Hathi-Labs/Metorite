/**
 * The Approval quick filter (APR-4, task 6427, `email_app_master_plan.md`
 * §26.4 item 6 and §26.7 APR-4 item 3).
 *
 * - `is:approval` parses to the flag pill `approval`, and the pill sends
 *   `approval=true` to the search.
 * - The Approval chip shows only with a facet count above 0. The server
 *   sends the count only for an org of EMAIL_APPROVAL_ASK_ORGS, so an org
 *   that is not listed never sees the chip, and no client flag exists.
 * - Each old chip keeps its rule: it shows while the facets are not known.
 */
import { describe, expect, it } from "vitest";
import {
  APPROVAL_OFF_TEXT,
  SearchFilter,
  addFilter,
  approvalFilterOff,
  filterKey,
  filterLabel,
  isFlagKind,
  parseQuery,
  quickChipShows,
  toSearchParams,
} from "./searchFilters";

const APPROVAL: SearchFilter = { kind: "approval", value: "" };

describe("the term is:approval", () => {
  it("parses to the flag pill, and leaves the other words as text", () => {
    const { filters, text } = parseQuery("invoice is:approval from:sunrise");
    expect(filters).toEqual([APPROVAL, { kind: "from", value: "sunrise" }]);
    expect(text).toBe("invoice");
  });

  it("reads any case, and a second term adds no second pill", () => {
    const { filters } = parseQuery("IS:Approval is:approval");
    expect(filters).toEqual([APPROVAL]);
    expect(addFilter(filters, APPROVAL)).toEqual([APPROVAL]);
  });

  it("is a flag pill with the label Approval", () => {
    expect(isFlagKind("approval")).toBe(true);
    expect(filterLabel(APPROVAL)).toBe("Approval");
    expect(filterKey(APPROVAL)).toBe("approval");
  });

  it("sends approval=true, and nothing without the pill", () => {
    expect(toSearchParams([APPROVAL]).approval).toBe(true);
    expect(toSearchParams([]).approval).toBeUndefined();
    expect(toSearchParams([{ kind: "unread", value: "" }]).approval).toBeUndefined();
  });

  it("keeps the Needs Reply tag pill beside it", () => {
    const both = addFilter([{ kind: "tag", value: "Needs Reply" }], APPROVAL);
    const params = toSearchParams(both);
    expect(params.labels).toEqual(["Needs Reply"]);
    expect(params.approval).toBe(true);
  });
});

describe("the Approval chip shows only with a count", () => {
  it("hides at a count of 0", () => {
    expect(quickChipShows("approval", 0, false)).toBe(false);
  });

  it("hides while the facets are not known (no count from the server)", () => {
    expect(quickChipShows("approval", null, false)).toBe(false);
  });

  it("shows with a count above 0", () => {
    expect(quickChipShows("approval", 3, false)).toBe(true);
  });

  it("stays while it is on, so the member can turn it off", () => {
    expect(quickChipShows("approval", 0, true)).toBe(true);
    expect(quickChipShows("approval", null, true)).toBe(true);
  });

  it("keeps the rule of the other chips (control)", () => {
    expect(quickChipShows("tag", null, false)).toBe(true);
    expect(quickChipShows("unread", null, false)).toBe(true);
    expect(quickChipShows("tag", 0, false)).toBe(false);
    expect(quickChipShows("uncategorized", 2, false)).toBe(true);
  });
});

describe("the Approval filter is off for an org that is not listed (APR-5 prep)", () => {
  const base = { folder: "INBOX", total: 3, unread: 0, uncategorized: 0, labels: {} };
  it("is off when the facets answer has no approval_mark key", () => {
    expect(approvalFilterOff(base)).toBe(true);
  });
  it("is on when the key is there, even at 0", () => {
    expect(approvalFilterOff({ ...base, approval_mark: 0 })).toBe(false);
    expect(approvalFilterOff({ ...base, approval_mark: 4 })).toBe(false);
  });
  it("is not known while the facets are not known", () => {
    expect(approvalFilterOff(null)).toBe(false);
  });
  it("says why in one line", () => {
    expect(APPROVAL_OFF_TEXT).toBe("The Approval filter is not on for your organization.");
  });
});
