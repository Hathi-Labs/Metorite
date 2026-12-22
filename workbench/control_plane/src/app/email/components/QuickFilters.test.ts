/**
 * The chip row of QuickFilters with the Approval chip (APR-4, task 6427).
 *
 * The curated Approval chip reads the top-level facet key `approval_mark`.
 * A member's own rule label "Approval" is a key of `labels`, and it keeps
 * its own chip, with the flag off and with the flag on (the APR-4 review,
 * P2). The React key of each chip is its filter key, so the two can show
 * together.
 */
import { describe, expect, it } from "vitest";
import type { MessageFacets } from "../lib/api";
import { filterKey } from "../lib/searchFilters";
import { visibleChips } from "./QuickFilters";

const off = () => false;

function facets(extra: Partial<MessageFacets>): MessageFacets {
  return { folder: "INBOX", total: 10, unread: 0, uncategorized: 0, labels: {}, ...extra };
}

describe("a rule label named Approval", () => {
  it("keeps its chip with the flag off (no mark key)", () => {
    const chips = visibleChips(facets({ labels: { approval: 2 } }), off);
    const keys = chips.map((c) => filterKey(c.f));
    expect(keys).toContain("tag:approval");
    expect(keys).not.toContain("approval");
  });

  it("shows beside the curated chip with the flag on, with unique keys", () => {
    const chips = visibleChips(
      facets({ labels: { approval: 2 }, approval_mark: 3 }),
      off
    );
    const keys = chips.map((c) => filterKey(c.f));
    expect(keys).toContain("tag:approval");
    expect(keys).toContain("approval");
    expect(new Set(keys).size).toBe(keys.length);
  });

  it("a label named approval_mark keeps its chip too", () => {
    const chips = visibleChips(facets({ labels: { approval_mark: 1 } }), off);
    expect(chips.map((c) => filterKey(c.f))).toEqual(["tag:approval_mark"]);
  });
});

describe("the curated Approval chip", () => {
  it("reads approval_mark and follows Needs reply", () => {
    const chips = visibleChips(
      facets({ labels: { "needs reply": 5 }, approval_mark: 3 }),
      off
    );
    expect(chips.map((c) => c.label)).toEqual(["Needs reply", "Approval"]);
  });

  it("hides at 0 and with no facets, and the old chips keep their rule", () => {
    expect(visibleChips(facets({ approval_mark: 0 }), off)).toEqual([]);
    const unknown = visibleChips(null, off).map((c) => c.label);
    expect(unknown).not.toContain("Approval");
    expect(unknown).toContain("Needs reply");
  });
});
