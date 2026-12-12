// "Apps you approved" (task 6229): the view for each state, the date words,
// and the fetch idiom. A failed load is never the empty line.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApprovedAppsView, type ApprovedAppsViewProps } from "./ApprovedApps";
import {
  APPROVED_EMPTY,
  approvalDate,
  fetchApprovedApps,
  withdrawApprovedApp,
} from "./lib/approvedApps";

const ROW = {
  id: "11111111-1111-1111-1111-111111111111",
  server: "Shaurrya",
  label: "List the invoices",
  operation: "list_invoices",
  approved_at: "2026-12-12T08:00:00+00:00",
  expires_at: "2027-01-11T08:00:00+00:00",
};

const view = (over: Partial<ApprovedAppsViewProps>) =>
  renderToStaticMarkup(
    createElement(ApprovedAppsView, {
      status: "ready", rows: [], busy: {}, errors: {}, onWithdraw: () => {}, onRetry: () => {},
      ...over,
    }),
  );

afterEach(() => vi.unstubAllGlobals());

describe("ApprovedAppsView", () => {
  it("says one plain line when empty", () => {
    const html = view({});
    expect(html).toContain("Apps you approved");
    expect(html).toContain(APPROVED_EMPTY.replace("'", "&#x27;"));
  });
  it("draws the app, what, the two dates and Withdraw", () => {
    const html = view({ rows: [ROW] });
    expect(html).toContain("Shaurrya");
    expect(html).toContain("List the invoices");
    expect(html).toContain("Approved 12 Dec 2026");
    expect(html).toContain("Until 11 Jan 2027");
    expect(html).toContain("Withdraw");
    expect(html).not.toContain("approved-apps-empty");
  });
  it("shows an error with Retry, never the empty line", () => {
    const html = view({ status: "error" });
    expect(html).toContain("Retry");
    expect(html).not.toContain("approved-apps-empty");
  });
  it("shows the error of one row", () => {
    expect(view({ rows: [ROW], errors: { [ROW.id]: "No." } })).toContain("No.");
  });
});

describe("approvalDate", () => {
  it("formats a date and keeps an odd value", () => {
    expect(approvalDate("2026-12-12T08:00:00+00:00")).toBe("12 Dec 2026");
    expect(approvalDate("soon")).toBe("soon");
  });
});

describe("the fetch idiom", () => {
  it("reads the list", async () => {
    const fetchMock = vi.fn(async (..._a: unknown[]) => new Response(JSON.stringify({ approvals: [ROW] })));
    vi.stubGlobal("fetch", fetchMock);
    expect(await fetchApprovedApps()).toEqual([ROW]);
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/me/mcp-approvals");
  });
  it("throws on a bad read, so it never looks empty", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 503 })));
    await expect(fetchApprovedApps()).rejects.toThrow();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));
    await expect(fetchApprovedApps()).rejects.toThrow();
  });
  it("withdraws with POST, and a 404 counts as done", async () => {
    const fetchMock = vi.fn(async (..._a: unknown[]) => new Response("{}", { status: 404 }));
    vi.stubGlobal("fetch", fetchMock);
    await withdrawApprovedApp(ROW.id);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(`/api/me/mcp-approvals/${ROW.id}/withdraw`);
    expect((fetchMock.mock.calls[0] as unknown[])[1]).toMatchObject({ method: "POST" });
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    await expect(withdrawApprovedApp(ROW.id)).rejects.toThrow();
  });
});
