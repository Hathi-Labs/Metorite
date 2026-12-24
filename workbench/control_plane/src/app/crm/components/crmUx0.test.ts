// CRM-UX-0 (task 4593): two P1 defects from the visual review at phone width.
//
// 1. The phone card cut the lead status in the middle of a word ("Contactec")
//    with no ellipsis. The status now keeps its width, and the longer details
//    (company, email) give way.
// 2. The Reports rows had fixed widths of 144 + 80 + 96 px. At 390 px the
//    amounts fell off the card. The widths now step down below `sm`.
//
// The captures are under ~/lanes/captures/crm-ux-0/ on aroh-dev-1.

import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { RecordCards } from "./RecordList";

const statuses = [
  { id: "l2", name: "Contacted", color: "#f59e0b", position: 1, type: "ongoing", is_default: false },
] as never;

describe("CRM-UX-0: the phone card keeps the status whole", () => {
  it("draws the status detail as shrink-0, and the other details as min-w-0 truncate", () => {
    const html = renderToStaticMarkup(
      createElement(RecordCards, {
        rows: [
          {
            id: "ld1",
            lead_name: "Vikram Gupta",
            status_id: "l2",
            status_name: "Contacted",
            organization_name: "Northwind Traders",
            email: "vikram.gupta@example.com",
          },
        ],
        columns: [
          { key: "lead_name", label: "Lead" },
          { key: "status_name", label: "Status" },
          { key: "organization_name", label: "Company" },
          { key: "email", label: "Email" },
        ],
        extra: [],
        ctx: { statuses, mode: "native" },
        onOpen: () => {},
      }),
    );
    const status = html.match(/<span class="([^"]*)" title="Status">/);
    const company = html.match(/<span class="([^"]*)" title="Company">/);
    expect(status?.[1]).toContain("shrink-0");
    expect(status?.[1]).not.toContain("truncate");
    expect(company?.[1]).toContain("min-w-0");
    expect(company?.[1]).toContain("truncate");
  });
});

describe("CRM-UX-0: the Reports rows fit a 390 px screen", () => {
  const src = readFileSync(new URL("./Reports.tsx", import.meta.url), "utf-8");

  it("gives no row cell a fixed width wider than w-24 below sm", () => {
    // Each fixed width in a stage row steps up only at `sm:`.
    expect(src).not.toMatch(/"w-36 shrink-0/);
    expect(src).toMatch(/w-24 shrink-0 truncate text-xs text-foreground sm:w-36/);
  });

  it("lets the bar give way, so the numbers stay on the card", () => {
    expect(src).not.toMatch(/"h-2 flex-1 overflow-hidden/);
    expect(src).toMatch(/h-2 min-w-0 flex-1 overflow-hidden/);
  });
});
