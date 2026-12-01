// CRM-UX-2: the polish of the CRM list. An empty list uses the shared
// empty state, the sort has no dead choice, and an email or a phone is a link.
// The runner has no DOM, so the list is rendered to a string.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { COLUMNS } from "../lib/columns";
import { SORTS } from "../lib/filters";
import { applySort, DEFAULT_VIEW } from "../lib/urlState";
import RecordList from "./RecordList";

const noop = () => undefined;
const base = {
  total: 0,
  loading: false,
  sort: null,
  direction: "asc" as const,
  onSort: noop,
  onOpen: noop,
};
const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf-8");

function list(props: Record<string, unknown>): string {
  return renderToStaticMarkup(createElement(RecordList, { ...base, ...props } as never));
}

describe("an empty list uses the shared empty state", () => {
  it("offers Clear filters on a filtered list, and keeps the pinned sentence", () => {
    const html = list({
      entity: "leads",
      rows: [],
      emptyNote: "Nothing matches this view.",
      filtered: true,
      onClearFilters: noop,
      onNew: noop,
    });
    expect(html).toContain("Nothing matches this view.");
    expect(html).toContain("Clear filters");
    expect(html).not.toMatch(/>New</);
  });

  it("offers New on an empty Native list", () => {
    const html = list({ entity: "leads", rows: [], emptyNote: "No records yet.", onNew: noop });
    expect(html).toContain("No records yet.");
    expect(html).toMatch(/>New</);
    expect(html).not.toContain("Clear filters");
  });

  it("offers no New in Mirror mode, where onNew is absent", () => {
    const html = list({ entity: "leads", rows: [], emptyNote: "No records yet." });
    expect(html).not.toMatch(/>New</);
  });

  it("is drawn by EmptyState, not one grey line", () => {
    expect(read("./RecordList.tsx")).toContain('from "@/components/EmptyState"');
  });
});

describe("the sort", () => {
  it("clears the sort on the empty phone choice", () => {
    const sorted = applySort(DEFAULT_VIEW, "amount");
    expect(applySort(sorted, "")).toMatchObject({ sort: null });
    expect(read("./RecordList.tsx")).not.toMatch(/if \(next && next/);
  });

  it("sorts deals by owner, as the gateway allows", () => {
    expect(SORTS.deals.map((s) => s.key)).toContain("owner_email");
    expect(COLUMNS.deals.find((c) => c.key === "owner_email")?.sort).toBe("owner_email");
  });

  it("marks the sorted header with aria-sort", () => {
    const rows = [{ id: "1", name: "A" }];
    const asc = list({ entity: "deals", rows, total: 1, sort: "amount", direction: "asc" });
    expect(asc).toContain('aria-sort="ascending"');
    const desc = list({ entity: "deals", rows, total: 1, sort: "amount", direction: "desc" });
    expect(desc).toContain('aria-sort="descending"');
    expect(list({ entity: "deals", rows, total: 1 })).not.toContain("aria-sort");
  });
});

describe("an email and a phone are links on a desktop list", () => {
  const rows = [
    { id: "1", first_name: "Asha", email: "asha@example.com", phone: "+91 98765 43210" },
    { id: "2", first_name: "Bad", email: "not an email", phone: "12" },
  ];
  const html = list({ entity: "contacts", rows, total: 2 });

  it("opens mailto and tel for a good value", () => {
    expect(html).toContain('href="mailto:asha@example.com"');
    expect(html).toContain('href="tel:+919876543210"');
  });

  it("keeps a bad value as text", () => {
    expect(html).toContain("not an email");
    expect(html).not.toContain("mailto:not");
    expect(html).not.toContain('href="tel:12"');
  });

  it("does not let the click reach the row", () => {
    expect(read("./RecordList.tsx")).toMatch(/href=\{value\.href\}\s*onClick=\{\(event\) => event\.stopPropagation\(\)\}/);
  });
});
