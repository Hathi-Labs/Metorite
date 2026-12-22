import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";

import { RUPEES_PER_CREDIT } from "@/app/settings/billing/lib/billing";

import {
  DEFAULT_SORT,
  USAGE_CAPABILITY,
  USAGE_COLUMNS,
  USAGE_CSV_URL,
  USAGE_STATUS_URL,
  USAGE_URL,
  afterRead,
  appNames,
  companyLine,
  creditCell,
  lastActiveCell,
  nextSort,
  notActive,
  readErrorText,
  readUsageReport,
  restLine,
  sortUsageRows,
  splitRows,
  type UsageReport,
  type UsageRow,
  usageCsvUrl,
} from "./usageTable";

/**
 * ORG-USAGE-1 (`launch_surface.md` §12.8, items (h), (i) and (g)): the sort,
 * the absence of a rank column, "Not available", and the rupee value on the
 * company line only.
 */

function row(over: Partial<UsageRow>): UsageRow {
  return {
    email: "a@x.test",
    name: "A",
    status: "active",
    days_active: 0,
    questions: 0,
    credits: "0.0000",
    apps: [],
    last_active: null,
    ...over,
  };
}

const ROWS: UsageRow[] = [
  row({ email: "c@x.test", name: "Chitra", questions: 9, days_active: 3, credits: "4.5000", apps: ["chat"] }),
  row({ email: "a@x.test", name: "anil", questions: 2, days_active: 1, credits: "12.0000", apps: ["chat", "projects"] }),
  row({ email: "b@x.test", name: "Bala", questions: 0, days_active: 0, credits: null }),
  row({ email: "d@x.test", name: "", questions: 0, days_active: 0, credits: "0.0000", last_active: "2026-12-01" }),
];

function report(over: Partial<UsageReport> = {}): UsageReport {
  return {
    window: { start: "2026-12-07", end: "2026-12-13", days: 7, tz: "Asia/Kolkata" },
    rows: ROWS,
    company: { members: 4, used: 2, questions: 11, credits: "17.5000" },
    rest: { credits: "1.0000" },
    ai: { available: true },
    ...over,
  };
}

describe("the sort", () => {
  it("opens sorted by name, A to Z, with the email for a blank name", () => {
    expect(DEFAULT_SORT).toEqual({ key: "name", direction: "asc" });
    const names = sortUsageRows(ROWS, "name", "asc").map((r) => r.email);
    expect(names).toEqual(["a@x.test", "b@x.test", "c@x.test", "d@x.test"]);
  });

  it("sorts by questions, and a second click turns the order round", () => {
    const up = sortUsageRows(ROWS, "questions", "asc").map((r) => r.questions);
    expect(up).toEqual([0, 0, 2, 9]);
    const turned = nextSort({ key: "questions", direction: "asc" }, "questions");
    expect(turned).toEqual({ key: "questions", direction: "desc" });
    const down = sortUsageRows(ROWS, turned.key, turned.direction).map((r) => r.questions);
    expect(down).toEqual([9, 2, 0, 0]);
    // A new column starts A to Z, low to high.
    expect(nextSort(turned, "credits")).toEqual({ key: "credits", direction: "asc" });
  });

  it("puts a credit that is not available after every number, in both directions", () => {
    const up = sortUsageRows(ROWS, "credits", "asc").map((r) => r.credits);
    expect(up).toEqual(["0.0000", "4.5000", "12.0000", null]);
    const down = sortUsageRows(ROWS, "credits", "desc").map((r) => r.credits);
    expect(down).toEqual(["12.0000", "4.5000", "0.0000", null]);
  });

  it("sorts never-active members last by last active", () => {
    const rows = [row({ email: "x@x.test", name: "X", last_active: "2026-12-12" }), ...ROWS];
    const order = sortUsageRows(rows, "last_active", "desc").map((r) => r.email);
    expect(order.slice(0, 2)).toEqual(["x@x.test", "d@x.test"]);
  });

  it("keeps the input order unchanged", () => {
    const before = ROWS.map((r) => r.email);
    sortUsageRows(ROWS, "questions", "desc");
    expect(ROWS.map((r) => r.email)).toEqual(before);
  });
});

describe("no rank and no score", () => {
  it("has the five counts and the member, and no rank column", () => {
    expect(USAGE_COLUMNS.map((c) => c.key)).toEqual([
      "name", "days_active", "questions", "credits", "apps", "last_active",
    ]);
    const words = USAGE_COLUMNS.map((c) => c.label.toLowerCase()).join(" ");
    for (const banned of ["rank", "score", "#", "position", "top", "least"]) {
      expect(words).not.toContain(banned);
    }
  });

  it("the tab draws no rank number and no colour for a low or a high person", () => {
    // The code only: the header comment states the rule in words.
    const tab = readFileSync(`${__dirname}/../UsageTab.tsx`, "utf8")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^\s*\/\/.*$/gm, "");
    expect(tab).not.toMatch(/rank|score/i);
    // A row never takes a status colour from its counts.
    expect(tab).not.toMatch(/text-(success|warning|destructive)[^"]*\}\s*>\s*\{row\.(questions|days_active)/);
  });

  it("filters the members with 0 days active", () => {
    expect(notActive(ROWS).map((r) => r.email)).toEqual(["b@x.test", "d@x.test"]);
  });

  it("counts one set of people: an invited or a suspended row is in no count", () => {
    const rows = [
      ...ROWS,
      row({ email: "s@x.test", name: "Suri", status: "suspended", questions: 4, days_active: 1 }),
      row({ email: "i@x.test", name: "Indu", status: "invited" }),
    ];
    const { members, others } = splitRows(rows);
    expect(members.map((r) => r.email)).toEqual(ROWS.map((r) => r.email));
    expect(others.map((r) => r.email)).toEqual(["s@x.test", "i@x.test"]);
    // The invited member with 0 days is not "not active this week".
    expect(notActive(rows).map((r) => r.email)).toEqual(["b@x.test", "d@x.test"]);
  });

  it("the tab counts the filter and the empty notice from the one set", () => {
    const tab = readFileSync(`${__dirname}/../UsageTab.tsx`, "utf8");
    expect(tab).toContain('count: report.company.members }');
    expect(tab).toContain("const idle = notActive(report.rows).length;");
    expect(tab).toContain("const nobody = report.company.used === 0;");
    expect(tab).toContain("othersLabel(groups.others.length)");
  });
});

describe("credits and the rupee value", () => {
  it("a row shows credits, never rupees", () => {
    expect(creditCell("12.0000")).toBe("12");
    expect(creditCell("4.5000")).toBe("4.5");
    expect(creditCell("12.0000")).not.toMatch(/₹|rs|inr/i);
  });

  it("a credit that the Console did not give reads Not available", () => {
    expect(creditCell(null)).toBe("Not available");
  });

  it("the company line is the one place with a rupee value", () => {
    const line = companyLine(report());
    // "used the app", so it never reads like the status count of Members.
    expect(line.used).toBe("2 of 4 members used the app this week");
    expect(line.used).not.toMatch(/\bactive\b/);
    expect(line.questions).toBe("11 questions from them");
    expect(line.credits).toContain("for the whole company");
    expect(line.credits).toContain("17.5 credits");
    expect(line.credits).toContain("₹");
    expect(line.credits).toContain(String(17.5 * RUPEES_PER_CREDIT));
    expect(restLine(report())).not.toContain("₹");
  });

  it("with the Console out, the company line says Not available and the rest line goes", () => {
    const out = report({ company: { members: 4, used: 2, questions: 11, credits: null }, rest: { credits: null } });
    expect(companyLine(out).credits).toBe("AI used: Not available");
    expect(restLine(out)).toBeNull();
  });
});

describe("the cells", () => {
  it("last active is a day in India, or 'Not in 90 days'", () => {
    expect(lastActiveCell(null)).toBe("Not in 90 days");
    // The gateway sends the India day, and no time zone of the browser moves it.
    expect(lastActiveCell("2026-12-14")).toBe("14 Dec 2026");
    // A time is no day (§12.2): the cell takes only `YYYY-MM-DD`.
    expect(lastActiveCell("2026-12-13T20:00:00Z")).toBe("Not in 90 days");
  });

  it("the apps show their names on hover", () => {
    expect(appNames(["chat", "projects", "studio"])).toBe("Chat, Projects, AI Studio");
  });
});

describe("the read", () => {
  it("reads a 200 answer and refuses a shape it cannot draw", () => {
    expect(readUsageReport(report())).not.toBeNull();
    expect(readUsageReport(null)).toBeNull();
    expect(readUsageReport({ rows: "x" })).toBeNull();
    expect(readUsageReport({ rows: [] })).toBeNull();
  });

  it("the hook reads the literal paths, so the chat parity fence sees them", () => {
    const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");
    expect(USAGE_URL).toBe("/api/admin/usage/members");
    expect(USAGE_STATUS_URL).toBe("/api/admin/usage/status");
    expect(hook).toContain('fetch("/api/admin/usage/members"');
    expect(hook).toContain('fetch("/api/admin/usage/status"');
  });

  it("a page open asks the check only, and the report reads when the tab opens", () => {
    const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");
    // Mutation: a report read in the effect of the check, or with no `open` guard -> red.
    expect(hook).toMatch(/if \(!enabled\) return;[\s\S]{0,120}await check\(\);/);
    expect(hook).toContain("if (!enabled || !open || checked !== true || asked.current) return;");
    const page = readFileSync(`${__dirname}/../OrganizationAdmin.tsx`, "utf8");
    expect(page).toContain('useUsageReport(canReadUsage, tab === "usage")');
  });
});

describe("who sees the tab (h)", () => {
  it("the page reads the usage only for a holder of admin:audit:read", () => {
    expect(USAGE_CAPABILITY).toBe("admin:audit:read");
    const page = readFileSync(`${__dirname}/../OrganizationAdmin.tsx`, "utf8");
    expect(page).toContain("hasCapability(access, USAGE_CAPABILITY)");
    // The tab draws only on a 200 answer of the check (§12.7).
    expect(page).toMatch(/\.\.\.\(usage\.shown\s*\?\s*\[/);
    // Never keyed on is_admin: a manager is an admin of the roster.
    expect(page).not.toMatch(/is_admin[^\n]*usage|usage[^\n]*is_admin/);
  });

  it("only a 401, a 403 or a 404 takes the tab away", () => {
    for (const status of [401, 403, 404]) expect(afterRead(status, null)).toBe("close");
    // Fix round 2: a 502 at a gateway restart is a fault, not a refusal.
    for (const status of [500, 502, 503, 504, 200]) expect(afterRead(status, null)).toBe("error");
    expect(afterRead(null, null)).toBe("error");
    expect(afterRead(200, report())).toBe("show");
  });

  it("the hook closes the tab only in the close branch", () => {
    const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");
    // Mutation: a close on a first read with no report (`!hasReport`) -> red.
    expect(hook.match(/setClosed\(true\)/g)).toHaveLength(1);
    expect(hook).toMatch(/next === "close"\) \{[\s\S]{0,200}setClosed\(true\)/);
    expect(hook).not.toMatch(/!hasReport\.current\)\s*\{[\s\S]{0,80}setClosed/);
    // Try again is `refresh`, which reads again with no `asked` guard.
    expect(hook).toContain("refresh: () => void load(),");
  });

  it("the words of a failed read say what happened and what to do", () => {
    const first = readErrorText(502, false);
    expect(first).toContain("Could not load the usage counts.");
    expect(first).toContain("502");
    expect(first).toContain("Try again.");
    expect(first).toContain("busy or restarting");
    // Task 6272: a 200 with a body that the tab cannot read is no busy server.
    const unread = readErrorText(200, false);
    expect(unread).toContain("cannot read");
    expect(unread).not.toContain("busy");
    expect(unread).toContain("Reload the page.");
    expect(unread).not.toContain("Try again.");
    expect(readErrorText(null, true)).toContain("The connection failed.");
    expect(readErrorText(null, true)).toContain("The table shows the last counts.");
  });
});

describe("the CSV of the report (ORG-USAGE-2c)", () => {
  it("goes through the BFF route and names the two days of the range", () => {
    expect(USAGE_CSV_URL).toBe("/api/admin/usage/members.csv");
    expect(usageCsvUrl("2025-11-01", "2025-11-30")).toBe(
      "/api/admin/usage/members.csv?start=2025-11-01&end=2025-11-30",
    );
  });

  it("has the columns of the table, which the gateway's CSV_HEADINGS repeats", () => {
    // `test_org_usage_sql.py` reads these labels and holds them equal to
    // `usage.py`'s `CSV_HEADINGS`.
    expect(USAGE_COLUMNS.map((c) => c.label)).toEqual([
      "Member",
      "Days active",
      "Questions",
      "AI used",
      "Apps used",
      "Last active",
    ]);
  });
});
