/**
 * CRX 6d (task 6114, crm_complete.md §12): the Recycle bin. The flag off draws no
 * section and no Delete. Nothing here decides who may act: the server does.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { binLine, binTimeline, deleteCopy, type BinRow } from "../lib/recycle";
import { visibleSections } from "../lib/settingsSections";
import { RecycleBinView } from "./RecycleBinCard";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");

const row: BinRow = {
  id: "1", entity: "organizations", title: "Asha Traders", deleted_by: "asha@x.test",
  deleted_at: "2026-12-11T00:00:00Z", goes_at: "2027-01-10T00:00:00Z", timeline_count: 3,
  left_out: 0,
};
const none = vi.fn();
const html = (more: Partial<ComponentProps<typeof RecycleBinView>> = {}) =>
  renderToStaticMarkup(
    createElement(RecycleBinView, {
      data: { total: 1, page: 1, page_size: 50, rows: [row] }, error: null, onSearch: none,
      onRetry: none, onMore: none, onPutBack: none, onRemove: none, ...more,
    }),
  );
const ids = (ctx: Parameters<typeof visibleSections>[0]) => visibleSections(ctx).map((s) => s.id);

describe("who sees it", () => {
  it("is a section of an admin of a Native CRM with the flag, and of nobody else", () => {
    const on = { isAdmin: true, mode: "native" as const, recycle: true };
    expect(ids(on)).toContain("recycle-bin");
    expect(ids({ ...on, recycle: undefined })).not.toContain("recycle-bin");
    expect(ids({ ...on, isAdmin: false })).not.toContain("recycle-bin");
    expect(ids({ ...on, mode: "mirror" })).not.toContain("recycle-bin");
  });

  it("gives a record no Delete while the flag is off", () => {
    expect(read("../page.tsx")).toMatch(/onDelete=\{\s*recycleFlag\s*\?/);
    expect(read("../lib/useCrmMode.ts")).toContain("?.recycle === true");
    expect(read("./OwnRecordMenu.tsx")).toContain("if (lines.length === 0) return null;");
  });
});

describe("the words", () => {
  it("says who, when and until when", () => {
    expect(binLine(row)).toMatch(/^Company · Deleted by asha@x\.test on .+ · Goes for good on 10 Jan/);
    expect(binLine({ ...row, deleted_by: "zoho" })).toContain("Deleted by Zoho on");
    expect(binTimeline(row)).toBe("3 timeline entries");
    expect(binTimeline({ ...row, timeline_count: 1 })).toBe("1 timeline entry");
    expect(binTimeline({ ...row, timeline_count: 0 })).toBeNull();
    expect(binTimeline({ ...row, left_out: 2 })).toBe(
      "3 timeline entries, and the 2 oldest were not kept",
    );
    expect(deleteCopy("organizations").title).toBe("Delete this company?");
  });
});

describe("the card", () => {
  it("has its own words for each state", () => {
    expect(html({ data: undefined })).toContain("Loading the Recycle bin…");
    const failed = html({ data: undefined, error: "It broke." });
    expect(failed).toContain("It broke.");
    expect(failed).toContain("Retry");
    const empty = { total: 0, page: 1, page_size: 50, rows: [] };
    expect(html({ data: empty })).toContain("The Recycle bin is empty.");
    expect(html({ data: empty })).not.toContain("data-page-filter");
    const missed = html({ data: empty, q: "zed" });
    expect(missed).toContain("No deleted record matches “zed”.");
    expect(missed).toContain("data-page-filter");
  });

  it("names the record in each button, and shows more only when there is more", () => {
    const one = html();
    expect(one).toContain('aria-label="Put back Asha Traders"');
    expect(one).toContain('aria-label="Delete Asha Traders for good"');
    expect(one).not.toContain("Show more");
    expect(html({ data: { total: 51, page: 1, page_size: 50, rows: [row] } })).toContain("1 of 51");
  });

  it("says what is not as it was after a restore, and why one did not work", () => {
    const back = html({
      restored: { entity: "leads", record_id: "9", title: "Asha", said: ["The stage X is gone."] },
    });
    expect(back).toContain("Asha is back.");
    expect(back).toContain("The stage X is gone.");
    expect(html({ actionError: "Your CRM has this record already." })).toContain('role="alert"');
  });
});
