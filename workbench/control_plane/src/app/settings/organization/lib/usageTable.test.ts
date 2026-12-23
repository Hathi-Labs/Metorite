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
  USAGE_MAX_DAYS,
  checkUsageRange,
  DOWNLOAD_REFUSED_TEXT,
  downloadUsageCsv,
  editRange,
  indiaToday,
  periodWords,
  rangeHeading,
  rangeRefusalText,
  rangeToday,
  usageCsvUrl,
  usageReportUrl,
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
    // ORG-USAGE-2d: the report read goes through the path builder of USAGE_URL.
    expect(hook).toContain("fetch(usageReportUrl(want)");
    expect(hook).toContain('fetch("/api/admin/usage/status"');
  });

  it("a page open asks the check only, and the report reads when the tab opens", () => {
    const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");
    // Mutation: a report read in the effect of the check, or with no `open` guard -> red.
    expect(hook).toMatch(/if \(!enabled\) return;[\s\S]{0,120}await check\(\);/);
    expect(hook).toContain("if (!enabled || !open || checked !== true || asked.current) return;");
    const page = readFileSync(`${__dirname}/../OrganizationAdmin.tsx`, "utf8");
    expect(page).toContain('useUsageReport(canReadUsage, tab === "usage", search)');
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
    expect(hook).toMatch(/next === "close"\) \{[\s\S]{0,260}setClosed\(true\)/);
    expect(hook).not.toMatch(/!hasReport\.current\)\s*\{[\s\S]{0,80}setClosed/);
    // Try again is `refresh`, which reads again with no `asked` guard.
    // ORG-USAGE-2d fix round 1: Refresh reads the wanted range.
    expect(hook).toContain("hasReport.current || wanted.current === null ? load(wanted.current) : follow(wanted.current)");
    expect(hook).toContain("refresh: () => void reader.refresh(),");
  });

  it("the words of a failed read say what happened and what to do", () => {
    const first = readErrorText(502, false);
    expect(first).toContain("Could not load the usage counts.");
    // J4: a member sees no bare HTTP code.
    expect(first).not.toContain("502");
    expect(first).toBe("Could not load the usage counts. The server may be busy or restarting. Try again.");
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

/**
 * ORG-USAGE-2d: the range of the tab, and Download CSV.
 *
 * Mutations (R7), each run on 2026-12-22, then restored:
 * (a) `editRange` sends the draft when one day or more is set, with no check.
 *     Red: 2 of 169, "one date sends nothing" and "an end before the start".
 * (b) `downloadUsageCsv` ignores the range, and it fetches `USAGE_CSV_URL`
 *     with no query. Red: 1 of 169, "Download asks the CSV of the range".
 */
describe("the range of the tab (ORG-USAGE-2d)", () => {
  const TODAY = "2026-12-22";

  it("the default sends no params", () => {
    expect(usageReportUrl(null)).toBe("/api/admin/usage/members");
    const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");
    // The first read, when the tab opens, is the range of the link, else the
    // default (ORG-USAGE-4b).
    expect(hook).toMatch(/asked\.current\) return;[\s\S]{0,80}await reader\.open\(\);/);
  });

  it("both dates send both", () => {
    expect(usageReportUrl({ start: "2025-11-01", end: "2025-11-30" })).toBe(
      "/api/admin/usage/members?start=2025-11-01&end=2025-11-30",
    );
    const first = editRange({ start: "2026-12-16", end: "2026-12-22" }, "start", "2026-11-01", TODAY);
    expect(first.send).toEqual({ start: "2026-11-01", end: "2026-12-22" });
    const second = editRange(first.draft, "end", "2026-11-30", TODAY);
    expect(second.send).toEqual({ start: "2026-11-01", end: "2026-11-30" });
    expect(second.reason).toBe("");
  });

  it("one date sends nothing", () => {
    const cleared = editRange({ start: "2026-12-16", end: "2026-12-22" }, "end", "", TODAY);
    expect(cleared.send).toBeNull();
    expect(cleared.draft).toEqual({ start: "2026-12-16", end: "" });
    // Fix round 2: an empty input is still being typed, so it shows no reason.
    expect(cleared.reason).toBe("");
    expect(editRange({ start: "", end: "" }, "start", "2026-12-01", TODAY).send).toBeNull();
  });

  it("an end before the start shows a reason and sends nothing", () => {
    const edit = editRange({ start: "2026-12-10", end: "2026-12-22" }, "end", "2026-12-09", TODAY);
    expect(edit.send).toBeNull();
    expect(edit.reason).toContain("The end day is before the start day.");
  });

  it("a span over 365 days shows a reason and sends nothing", () => {
    expect(USAGE_MAX_DAYS).toBe(365);
    // 2025-12-23 to 2026-12-22 is 365 days, both inside.
    expect(checkUsageRange("2025-12-23", TODAY, TODAY).range).not.toBeNull();
    const over = checkUsageRange("2025-12-22", TODAY, TODAY);
    expect(over.range).toBeNull();
    expect(over.reason).toBe("The range is longer than 365 days. Choose a shorter range.");
  });

  it("an end after today, or a start before 2000, sends nothing", () => {
    expect(checkUsageRange("2026-12-01", "2026-12-23", TODAY).reason).toContain("after today");
    expect(checkUsageRange("1999-12-31", "2000-01-05", TODAY).reason).toContain("before 1 Jan 2000");
    expect(checkUsageRange("2026-02-30", "2026-03-01", TODAY).range).toBeNull();
  });

  it("today is the day in India", () => {
    // 20:00 UTC on 22 Dec is 01:30 on 23 Dec in India.
    expect(indiaToday(new Date("2026-12-22T20:00:00Z"))).toBe("2026-12-23");
    expect(indiaToday(new Date("2026-12-22T10:00:00Z"))).toBe("2026-12-22");
  });

  // Fix round 1: today of the range is the later of the clock and the report.
  it("today of the range follows the clock past midnight, and never falls behind the report", () => {
    const shown = report({ window: { start: "2026-12-16", end: "2026-12-22", days: 7, tz: "Asia/Kolkata" } });
    // 18:31 UTC on 22 Dec is 00:01 on 23 Dec in India.
    expect(rangeToday(new Date("2026-12-22T18:31:00Z"), shown, false)).toBe("2026-12-23");
    // A clock that runs behind the server takes the end day of the report.
    expect(rangeToday(new Date("2026-12-21T10:00:00Z"), shown, false)).toBe("2026-12-22");
    expect(rangeToday(new Date("2026-12-22T10:00:00Z"), null, false)).toBe("2026-12-22");
    const bad = report({ window: { start: "x", end: "not a day", days: 7, tz: "Asia/Kolkata" } });
    expect(rangeToday(new Date("2026-12-22T10:00:00Z"), bad, false)).toBe("2026-12-22");
  });

  // Task 6574: a link can name a range that ends after today.
  it("a chosen range that ends after today does not move today", () => {
    const linked = report({ window: { start: "2026-12-21", end: "2026-12-27", days: 7, tz: "Asia/Kolkata" } });
    const now = new Date("2026-12-22T10:00:00Z");
    expect(rangeToday(now, linked, true)).toBe("2026-12-22");
    // So the check refuses a day after today that the admin picks.
    expect(checkUsageRange("2026-12-21", "2026-12-23", rangeToday(now, linked, true)).range).toBeNull();
  });

  it("a 422 shows the server's reason", () => {
    expect(rangeRefusalText({ detail: "'end' is before 'start'" })).toBe(
      "The server refused this range: 'end' is before 'start'. Choose two other days.",
    );
    expect(rangeRefusalText({ detail: [{ msg: "bad" }] })).toBe(
      "The server refused this range. Choose two other days.",
    );
    const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");
    // A 422 keeps the last good table: it sets the reason and returns early.
    expect(hook).toMatch(/res\.status === 422\) \{[\s\S]{0,200}setRangeError\(rangeRefusalText\(body\)\);\s*return;/);
  });

  it("the heading of a range names its two days and its length", () => {
    const nov = report({ window: { start: "2025-11-01", end: "2025-11-30", days: 30, tz: "Asia/Kolkata" } });
    expect(rangeHeading(nov)).toBe("1 Nov 2025 to 30 Nov 2025 · 30 days");
    expect(periodWords(nov, true)).toBe("in these 30 days");
    expect(companyLine(nov, periodWords(nov, true)).used).toBe(
      "2 of 4 members used the app in these 30 days",
    );
    // The default keeps the words of the tab.
    expect(periodWords(report(), false)).toBe("this week");
    expect(companyLine(report()).used).toBe("2 of 4 members used the app this week");
  });
});

describe("Download CSV (ORG-USAGE-2d)", () => {
  const NOV = { start: "2025-11-01", end: "2025-11-30" };

  it("Download asks the CSV of the range and saves the server's file name", async () => {
    const calls: string[] = [];
    const saved: { name: string; size: number }[] = [];
    const fetchImpl = (async (url: string) => {
      calls.push(url);
      return new Response("Member\r\n", {
        status: 200,
        headers: {
          "content-type": "text/csv; charset=utf-8",
          "content-disposition": 'attachment; filename="usage-2025-11-01-to-2025-11-30.csv"',
        },
      });
    }) as unknown as typeof fetch;
    const result = await downloadUsageCsv(NOV, fetchImpl, (blob, name) =>
      saved.push({ name, size: blob.size }),
    );
    expect(result).toEqual({ message: "", range: false });
    expect(calls).toEqual([usageCsvUrl("2025-11-01", "2025-11-30")]);
    expect(calls[0]).toBe("/api/admin/usage/members.csv?start=2025-11-01&end=2025-11-30");
    expect(saved).toEqual([{ name: "usage-2025-11-01-to-2025-11-30.csv", size: 8 }]);
  });

  it("a 422 of the CSV shows its reason and saves nothing", async () => {
    const fetchImpl = (async () =>
      new Response(JSON.stringify({ detail: "a range is at most 365 days" }), {
        status: 422,
        headers: { "content-type": "application/json" },
      })) as unknown as typeof fetch;
    let saved = 0;
    const result = await downloadUsageCsv(NOV, fetchImpl, () => (saved += 1));
    expect(result).toEqual({
      message: "The server refused this range: a range is at most 365 days. Choose two other days.",
      range: true,
    });
    expect(saved).toBe(0);
  });

  it("another fault says what happened", async () => {
    const down = (async () => new Response("", { status: 502 })) as unknown as typeof fetch;
    const busy = await downloadUsageCsv(NOV, down, () => {});
    expect(busy.message).toBe(
      "Could not download the file. The server may be busy or restarting. Try again.",
    );
    expect(busy.message).not.toContain("502");
    expect(busy.range).toBe(false);
    const cut = (async () => {
      throw new TypeError("network");
    }) as unknown as typeof fetch;
    const failed = await downloadUsageCsv(NOV, cut, () => {});
    expect(failed.message).toContain("The connection failed.");
    expect(failed.range).toBe(false);
  });

  // Fix round 1: Try again cannot help a 403 or a 404, so the words say why.
  it("a 403 or a 404 says that the report is not available to this account", async () => {
    for (const status of [403, 404]) {
      const refused = (async () => new Response("", { status })) as unknown as typeof fetch;
      const result = await downloadUsageCsv(NOV, refused, () => {});
      expect(result).toEqual({ message: DOWNLOAD_REFUSED_TEXT, range: false });
      expect(result.message).not.toContain("Try again");
    }
    // U6: the words give a step that the admin can take.
    expect(DOWNLOAD_REFUSED_TEXT).toBe(
      "Could not download the file. The usage report is not available to this account. " +
        "Reload the page. If it still fails, ask the owner of the organisation for access.",
    );
  });
});
