/**
 * The Company map screen, drawn to markup (MAP-2, task 5811).
 *
 * R7 fences named here:
 *   • a list of records with no row says so, and draws no empty list;
 *   • on a phone, "Where to look first" follows the stages, each row with its act;
 *   • a page turn keeps the old rows and the pager, dimmed and busy, with no skeleton;
 *   • a failed page turn puts its alert above the kept rows and the pager.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { recordsEmpty, type CompanyMapReport, type MapRecords } from "../lib/companyMap";
import { FIXTURE } from "../lib/fixture";
import { PhoneList, RecordList, RecordsBody } from "./CompanyMap";

const report = (): CompanyMapReport => structuredClone(FIXTURE);
const none: MapRecords = { total: 0, page: 1, page_size: 50, rows: [] };
const one: MapRecords = {
  total: 1, page: 1, page_size: 50,
  rows: [{ id: "d1", kind: "deal", name: "Lathe for Unit 4", owner_email: "ae@example.com", stage: "Lost", entered_at: null, amount: 50_000, currency: "INR" }],
};

describe("the records of a leak", () => {
  it("a list with no row says so, and draws no list", () => {
    for (const mine of [false, true]) {
      const html = renderToStaticMarkup(<RecordList data={none} report={report()} label="Quotes lost" mine={mine} />);
      expect(html).toContain("data-records-empty");
      expect(html).toContain(recordsEmpty(mine).replace(/'/g, "&#x27;"));
      expect(html).not.toContain("<ul");
    }
  });
  it("a row links to its record and names the owner of the deal", () => {
    const html = renderToStaticMarkup(<RecordList data={one} report={report()} label="Quotes lost" mine={false} />);
    expect(html).toContain('href="/crm?deal=d1"');
    expect(html).toContain("ae@example.com");
    expect(html).not.toContain("data-records-empty");
  });
});

describe("a page turn", () => {
  const page1: MapRecords = { ...one, total: 60 };
  const draw = (view: Parameters<typeof RecordsBody>[0]["view"], page: number) => renderToStaticMarkup(
    <RecordsBody view={view} page={page} report={report()} label="Quotes lost" mine={false} onPage={() => {}} onRetry={() => {}} />);
  it("keeps the rows of the old page and the pager while the next page reads", () => {
    const html = draw({ kind: "list", data: page1, busy: true }, 2);
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain("opacity-60");
    expect(html).toContain("Lathe for Unit 4");
    expect(html).toContain("Reading page 2 of 2");
    expect(html).toContain(">Back<");
    expect(html).not.toContain("Reading the records");
  });
  it("draws the page plainly when it is here, and a skeleton only on the first read", () => {
    const html = draw({ kind: "list", data: page1, busy: false }, 1);
    expect(html).toContain('aria-busy="false"');
    expect(html).not.toContain("opacity-60");
    expect(html).toContain("Page 1 of 2");
    expect(draw({ kind: "first" }, 1)).toContain("Reading the records");
    expect(draw({ kind: "failed", data: null }, 1)).toContain("The records did not load");
  });
  it("a failed page turn puts its alert above the kept rows, dimmed, with the pager", () => {
    const html = draw({ kind: "failed", data: page1 }, 2);
    expect(html.indexOf('role="alert"')).toBeGreaterThan(-1);
    expect(html.indexOf('role="alert"')).toBeLessThan(html.indexOf("Lathe for Unit 4"));
    expect(html).toContain("opacity-60");
    expect(html).toContain("Page 2 of 2 did not load");
    expect(html).toContain(">Try again<");
    expect(html).toContain(">Back<");
  });
});

describe("the phone", () => {
  it("follows the stages with the rows of Where to look first, each with its act", () => {
    const html = renderToStaticMarkup(<PhoneList report={report()} pick={null} onPick={() => {}} mine={false} />);
    const look = html.indexOf("data-phone-look");
    expect(look).toBeGreaterThan(html.indexOf("Orders won"));
    const rows = html.slice(look);
    for (const key of ["lost", "lost_before_quote", "not_answered"]) expect(rows).toContain(`data-leak-row="${key}"`);
    expect(rows).toContain("See the 104 records");
    expect(rows).toContain("See the 61 records");
  });
  it("a picked leak opens its records in place of the rows", () => {
    const html = renderToStaticMarkup(<PhoneList report={report()} pick={{ kind: "leak", key: "lost" }} onPick={() => {}} mine={false} />);
    const rows = html.slice(html.indexOf("data-phone-look"));
    expect(rows).not.toContain("data-leak-row");
    expect(rows).toContain("Ask Mira about this");
    expect(rows).toContain("Each quote shows the owner of its deal.");
  });
});
