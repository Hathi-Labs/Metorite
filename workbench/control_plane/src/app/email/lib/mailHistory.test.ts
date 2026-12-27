// WS-17 HIST-3 (task 5264): one dialog for both doors, one estimate, and the
// run of older mail in the sync banner.
//
// Spec: `project-docs/specs/email_app_master_plan.md` §14.4.5b, "Two doors,
// one dialog". The routes are HIST-2 (extend, Stop) and HIST-1 (estimate).
//
// vitest here runs in the node environment. So each state of the dialog is
// run from `mailHistory.ts`, the banner is drawn with `renderToStaticMarkup`,
// and the wiring of the doors is held by a source scan with the comments
// stripped.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { isKnownIcon } from "@/lib/icons";

import { SyncBanner } from "../components/SyncBanner";
import {
  CEILING_DAYS,
  HISTORY_CHOICE_MONTHS,
  HISTORY_END_LINES,
  HISTORY_PROBE_BODY,
  HISTORY_STORAGE_LINK,
  MAIL_HISTORY_COPY,
  ONE_START_DETAIL,
  currentStart,
  dateRange,
  estimateReady,
  extendBody,
  firstOpenChoice,
  formatSize,
  historyChoices,
  historyEnds,
  historyLine,
  historyProbeOn,
  roughCount,
  type EstimateRead,
  type HistoryChoiceView,
} from "./mailHistory";
import { syncBanners, SYNC_BANNER_LINES } from "./onboarding";
import { BYTES_PER_MB } from "./storage";
import type { EmailAccount } from "./types";

const EMAIL_APP = join(__dirname, "..");
const read = (rel: string) => readFileSync(join(EMAIL_APP, rel), { encoding: "utf-8" });
const codeOnly = (src: string) =>
  src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) return walk(full);
    return /\.(tsx?)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [full] : [];
  });
}

const DAY = 86_400_000;
const NOW = new Date("2026-12-06T12:00:00Z");
const GB2 = 2048 * BYTES_PER_MB;
const daysAgo = (n: number) => new Date(NOW.getTime() - n * DAY).toISOString();

type Box = Pick<EmailAccount, "id" | "emailAddress"> & Partial<EmailAccount>;
/** A mailbox that holds 2 months of mail: 1,000 mails in 200 MB. */
const box: Box = {
  id: "a",
  emailAddress: "vj@fracktal.in",
  displayLabel: "Fracktal",
  colorSlot: 2,
  importSince: daysAgo(60),
  initialSyncDone: true,
  importPhase: "done",
  storedBytes: 200 * BYTES_PER_MB,
  storageLimitBytes: GB2,
};
const stats = { messages: 1000 };

/** The estimate asked with `since` = the current start: 1,000 mails now. */
function ready(presets: Record<number, number | null>, maxDays = 730, base: number | null = 1000): EstimateRead {
  return estimateReady({
    maxDays,
    choices: [
      ...Object.entries(presets).map(([m, messages]) => ({ months: Number(m), since: "", messages })),
      { months: null, since: "", messages: base },
    ],
  });
}

const view = (views: HistoryChoiceView[], key: number | "date") => views.find((v) => v.key === key)!;

describe("mail-history: the gate", () => {
  it("is on only for 422 with the detail of the extend route", () => {
    expect(historyProbeOn(422, ONE_START_DETAIL)).toBe(true);
    expect(historyProbeOn(404, "Not found")).toBe(false);
    expect(historyProbeOn(404, "Account not found")).toBe(false);
    // A 422 of FastAPI's own body check, or any other refusal, is not on.
    expect(historyProbeOn(422, [{ msg: "bad" }])).toBe(false);
    expect(historyProbeOn(409, ONE_START_DETAIL)).toBe(false);
    expect(historyProbeOn(undefined, undefined)).toBe(false);
  });

  it("asks the extend route with a body that names no start, so it never writes", () => {
    expect(HISTORY_PROBE_BODY).toEqual({});
    const api = codeOnly(read("lib/api.ts"));
    const probe = api.slice(api.indexOf("export async function probeMailHistory"), api.indexOf("export async function extendMailHistory"));
    expect(probe).toContain("/import/extend");
    expect(probe).toContain("JSON.stringify(HISTORY_PROBE_BODY)");
    expect(probe).toContain("historyProbeOn(err.status, err.detail)");
    // The detail is the route's own text, word for word.
    const route = readFileSync(
      join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/email/transport/import_history.py"),
      { encoding: "utf-8" },
    );
    expect(route).toContain(`ONE_START_DETAIL = "${ONE_START_DETAIL}"`);
  });

  it("adds no second flag: no file of the app names the flag or a flags route", () => {
    for (const f of walk(EMAIL_APP)) {
      const src = codeOnly(readFileSync(f, { encoding: "utf-8" }));
      expect(src, f).not.toMatch(/EMAIL_HISTORY_EXTEND|email_history_extend|historyExtendEnabled/);
    }
  });
});

describe("mail-history: the line of each mailbox", () => {
  it("reads since, the count and the size of the limit", () => {
    expect(historyLine(box, stats, NOW, "en-US")).toBe(
      "Mail history: since 7 Oct 2026 · 1,000 mails · 200 MB of 2 GB",
    );
  });

  it("leaves out a part with no value", () => {
    expect(historyLine({ ...box, storedBytes: null }, null, NOW, "en-US")).toBe("Mail history: since 7 Oct 2026");
  });

  it("takes 180 days for a mailbox with no start", () => {
    expect(currentStart({ importSince: null }, NOW).toISOString()).toBe(daysAgo(CEILING_DAYS));
  });

  it("rounds a count and writes a size", () => {
    expect(roughCount(4213, "en-US")).toBe("4,200");
    expect(roughCount(87, "en-US")).toBe("87");
    expect(formatSize(640 * BYTES_PER_MB, "en-US")).toBe("640 MB");
    expect(formatSize(GB2, "en-US")).toBe("2 GB");
    expect(formatSize(1000, "en-US")).toBe("less than 1 MB");
  });
});

describe("mail-history: the dialog", () => {
  it("offers 3, 6, 12 and 24 months and a date", () => {
    const views = historyChoices(box, ready({ 3: 1600, 6: 3000, 12: 5200, 24: 9000 }), stats, NOW);
    expect(views.map((v) => v.key)).toEqual([...HISTORY_CHOICE_MONTHS, "date"]);
    expect(views.map((v) => v.label)).toEqual(["3 months", "6 months", "12 months", "24 months", MAIL_HISTORY_COPY.date]);
  });

  it("shows the estimate of each choice: the new mail only, and its size", () => {
    // 1,000 mails of 200 MB: 0.2 MB each. 3 months holds 1,600, so 600 are new.
    const views = historyChoices(box, ready({ 3: 1600, 6: 4200, 12: 5200, 24: 9000 }), stats, NOW, { locale: "en-US" });
    expect(view(views, 3).estimate).toBe("about 600 mails, about 120 MB");
    expect(view(views, 6).estimate).toBe("about 3,200 mails, about 640 MB");
    expect(view(views, 24).estimate).toBe("about 8,000 mails, about 1.6 GB");
    for (const v of views.slice(0, 4)) expect(v.disabled).toBe(false);
    expect(firstOpenChoice(views)).toBe(3);
  });

  it("turns off a choice that is not earlier than the current start", () => {
    // The mailbox holds 4 months, so 3 months adds nothing.
    const views = historyChoices({ ...box, importSince: daysAgo(120) }, ready({ 3: 900, 6: 1300, 12: 2000, 24: 3000 }), stats, NOW);
    expect(view(views, 3)).toMatchObject({ disabled: true, reason: MAIL_HISTORY_COPY.already, estimate: null });
    expect(view(views, 6).disabled).toBe(false);
    expect(firstOpenChoice(views)).toBe(6);
  });

  it("turns off a choice past the bound of today", () => {
    const views = historyChoices(box, ready({ 3: 1600, 6: 3000 }, CEILING_DAYS), stats, NOW);
    expect(view(views, 12)).toMatchObject({ disabled: true, reason: MAIL_HISTORY_COPY.notYet });
    expect(view(views, 24)).toMatchObject({ disabled: true, reason: MAIL_HISTORY_COPY.notYet });
    expect(view(views, 6).disabled).toBe(false);
  });

  it("says when a choice passes the 2 GB limit", () => {
    // 1.9 GB stored: 24 months adds about 1,600 MB more.
    const full = { ...box, storedBytes: 1900 * BYTES_PER_MB };
    const views = historyChoices(full, ready({ 3: 1010, 6: 1100, 12: 1500, 24: 9000 }), stats, NOW);
    expect(view(views, 24).overLimit).toBe(true);
    expect(view(views, 3).overLimit).toBe(false);
    expect(MAIL_HISTORY_COPY.overLimit("2 GB")).toBe(
      "This passes the 2 GB limit. The import stops when the mailbox is full.",
    );
  });

  it("says that the estimate took too long, and still lets the member import", () => {
    const views = historyChoices(box, { kind: "timeout" }, stats, NOW);
    for (const v of views.slice(0, 2)) expect(v.estimate).toBe(MAIL_HISTORY_COPY.timeout);
    // With no answer the bound is unknown, so 12 and 24 months stay open.
    expect(view(views, 12).disabled).toBe(false);
    expect(extendBody(firstOpenChoice(views), "", dateRange(box, { kind: "timeout" }, NOW))).toEqual({ months: 3 });
  });

  it.each<[string, EstimateRead]>([
    ["loading", { kind: "loading" }],
    ["a timeout", { kind: "timeout" }],
    ["a failure", { kind: "failed" }],
  ])("keeps 12 and 24 months open while the estimate is %s, and the route answers 409", (_n, read) => {
    const views = historyChoices(box, read, stats, NOW);
    for (const m of [12, 24]) expect(view(views, m)).toMatchObject({ disabled: false, reason: null });
    expect(dateRange(box, read, NOW).min).toBe(daysAgo(730).slice(0, 10));
  });

  it("keeps the bound of 180 days when the estimate route is off (404)", () => {
    const views = historyChoices(box, { kind: "none" }, stats, NOW);
    expect(view(views, 12)).toMatchObject({ disabled: true, reason: MAIL_HISTORY_COPY.notYet });
    expect(view(views, 24).disabled).toBe(true);
    expect(view(views, 6).disabled).toBe(false);
  });

  it("says nothing about an estimate while the estimate route is off", () => {
    const views = historyChoices(box, { kind: "none" }, stats, NOW);
    for (const v of views) expect(v.estimate).toBeNull();
  });

  it("names a choice that the provider did not count", () => {
    const views = historyChoices(box, ready({ 3: null, 6: 3000 }), stats, NOW);
    expect(view(views, 3).estimate).toBe(MAIL_HISTORY_COPY.noCount);
  });

  it("shows the estimate while it loads, and after a failure", () => {
    expect(view(historyChoices(box, { kind: "loading" }, stats, NOW), 3).estimate).toBe(MAIL_HISTORY_COPY.estimating);
    expect(view(historyChoices(box, { kind: "failed" }, stats, NOW), 3).estimate).toBe(MAIL_HISTORY_COPY.failed);
  });

  it("shows no size before the meter or the count is known", () => {
    const views = historyChoices({ ...box, storedBytes: null }, ready({ 3: 1600 }), stats, NOW, { locale: "en-US" });
    expect(view(views, 3).estimate).toBe("about 600 mails");
  });

  it("takes a date inside the range, and sends it as since", () => {
    const r = ready({ 3: 1600 });
    const range = dateRange(box, r, NOW);
    expect(range.max).toBe(daysAgo(61).slice(0, 10));
    expect(range.min).toBe(daysAgo(730).slice(0, 10));
    expect(extendBody("date", "2026-01-15", range)).toEqual({ since: "2026-01-15" });
    expect(extendBody("date", "2026-11-30", range)).toBeNull(); // not earlier
    expect(extendBody("date", "2020-01-01", range)).toBeNull(); // past 24 months
    expect(extendBody("date", "2026-02-31", range)).toBeNull(); // no such day
    expect(extendBody(6, "", range)).toEqual({ months: 6 });
    const views = historyChoices(box, r, stats, NOW, { date: "2026-01-15", dateCount: 4000, locale: "en-US" });
    expect(view(views, "date").estimate).toBe("about 3,000 mails, about 600 MB");
    expect(view(views, "date").long).toBe(false);
  });

  it("warns that a window over 12 months can use more AI credits", () => {
    const views = historyChoices(box, ready({ 24: 9000 }), stats, NOW);
    expect(view(views, 24).long).toBe(true);
    expect(view(views, 12).long).toBe(false);
  });

  it("says that older mail runs no rules and links Process past emails", () => {
    expect(MAIL_HISTORY_COPY.noRules).toMatch(/runs no rules until you ask/);
    // Task 6920: the Insights job reads the history (D-EM-76), so the dialog
    // says so, and never that Insights waits for the member.
    expect(MAIL_HISTORY_COPY.noRules).toContain(
      "If Insights is on for this mailbox, it reads this mail too, and that can use AI credits.",
    );
    expect(MAIL_HISTORY_COPY.noRules).not.toMatch(/no Insights/);
    expect(MAIL_HISTORY_COPY.long).toContain("AI credits");
    const dialog = codeOnly(read("components/ImportOlderMailDialog.tsx"));
    expect(dialog).toContain("history.onProcessPast(account)");
    expect(dialog).toContain("MAIL_HISTORY_COPY.processPast");
  });
});

describe("mail-history: one dialog for both doors", () => {
  it("each door opens ImportOlderMailDialog with the history form", () => {
    const page = codeOnly(read("page.tsx"));
    const section = codeOnly(read("components/automation/ai-settings/MailHistorySection.tsx"));
    for (const src of [page, section]) {
      expect(src).toMatch(/<ImportOlderMailDialog\b/);
      expect(src).toMatch(/history=\{/);
    }
    expect(page).toContain("historyLine={(a) => (mailHistory.on(a.id)");
    expect(section).toContain("MAIL_HISTORY_SECTION");
  });

  it("no other file draws the dialog, the estimate read or the extend", () => {
    const owners: Record<string, string[]> = {
      fetchImportEstimate: ["components/ImportOlderMailDialog.tsx", "lib/api.ts"],
      extendMailHistory: ["lib/api.ts", "page.tsx"],
    };
    const files = walk(EMAIL_APP).map((f) => [f.replace(/\\/g, "/").split("/app/email/")[1], codeOnly(readFileSync(f, { encoding: "utf-8" }))] as const);
    for (const [name, allowed] of Object.entries(owners)) {
      const users = files.filter(([, src]) => src.includes(name)).map(([f]) => f).sort();
      expect(users, name).toEqual(allowed.sort());
    }
    expect(files.filter(([, src]) => src.includes("MAIL_HISTORY_COPY.title")).map(([f]) => f)).toEqual([
      "components/ImportOlderMailDialog.tsx",
    ]);
  });

  it("both doors share one probe and one extend path, which clears the old end", () => {
    const page = codeOnly(read("page.tsx"));
    const section = codeOnly(read("components/automation/ai-settings/MailHistorySection.tsx"));
    // One hook instance, passed down. The section runs no probe of its own.
    expect(page.match(/useMailHistory\(/g)).toHaveLength(1);
    expect(section).not.toMatch(/useMailHistory\(|probeMailHistory|extendMailHistory/);
    expect(page).toContain("mailHistory={mailHistory}");
    expect(page).toContain("onExtendHistory={extendHistory}");
    // The shared path clears the Stop mark and the old end row of the mailbox.
    const body = page.slice(page.indexOf("const extendHistory = useCallback"));
    const path = body.slice(0, body.indexOf("[refreshAccounts]"));
    expect(path).toContain("setHistoryEndRows((rows) => rows.filter((r) => r.id !== id))");
    expect(path).toContain("setHistoryStopped(");
    expect(section).toContain("onExtend,");
  });

  it("uses the primitives and the tokens, and no control of its own", () => {
    for (const rel of [
      "components/ImportOlderMailDialog.tsx",
      "components/automation/ai-settings/MailHistorySection.tsx",
      "components/SyncBanner.tsx",
    ]) {
      const src = codeOnly(read(rel));
      expect(src, rel).not.toMatch(/<button\b|<input\b|<select\b/);
      expect(src, rel).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\b(rgb|hsl)a?\(|text-white|bg-black/);
    }
    const dialog = codeOnly(read("components/ImportOlderMailDialog.tsx"));
    expect(dialog).toMatch(/import Modal from "@\/components\/ui\/Modal"/);
    expect(dialog).toMatch(/import \{ Input \} from "@\/components\/ui\/Input"/);
  });
});

describe("mail-history: the run in the sync banner", () => {
  const running: Box = { ...box, importPhase: "history", importCount: 1240, importEstimate: null };
  const draw = (accounts: Box[], ends: { account: Box; kind: "done" | "stopped" | "limit" }[] = []) =>
    renderToStaticMarkup(
      createElement(SyncBanner<Box>, {
        rows: syncBanners(accounts, null, { locale: "en-US" }),
        onStop: () => undefined,
        ends,
        onStorage: () => undefined,
        onDismissEnd: () => undefined,
      }),
    );

  it("draws a running row: 'Importing older mail', the count and Stop", () => {
    const rows = syncBanners([running], null, { locale: "en-US" });
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ phase: "history", line: SYNC_BANNER_LINES.history, percent: null });
    expect(rows[0].detail).toBe("1,240 messages so far");
    const out = draw([running]);
    expect(out).toContain(">Importing older mail<");
    expect(out).toContain("1,240 messages so far");
    expect(out).toContain('aria-label="Stop, vj@fracktal.in"');
  });

  it("draws no Stop on a first import", () => {
    const out = draw([{ ...running, initialSyncDone: false, importPhase: "importing" }]);
    expect(out).not.toContain("Stop, vj@fracktal.in");
  });

  it("ends as done when the run read down to its date", () => {
    const ended = historyEnds([running], [{ ...box, importPhase: "done" }], new Set());
    expect(ended.map((e) => e.kind)).toEqual(["done"]);
    const out = draw([], ended);
    expect(out).toContain(HISTORY_END_LINES.done);
    expect(out).toContain('data-history-end="done"');
    expect(out).toContain(HISTORY_STORAGE_LINK);
  });

  it("ends as stopped after the member's Stop", () => {
    const ended = historyEnds([running], [{ ...box, importPhase: "done" }], new Set(["a"]));
    expect(ended.map((e) => e.kind)).toEqual(["stopped"]);
    expect(draw([], ended)).toContain(HISTORY_END_LINES.stopped);
  });

  it("ends at the storage limit when the meter is full", () => {
    const ended = historyEnds([running], [{ ...box, importPhase: "done", storedBytes: GB2 }], new Set());
    expect(ended.map((e) => e.kind)).toEqual(["limit"]);
    const out = draw([], ended);
    expect(out).toContain(HISTORY_END_LINES.limit);
    expect(out).toContain(HISTORY_STORAGE_LINK);
  });

  it("draws no end for a run that still runs, or for a mailbox with no run", () => {
    expect(historyEnds([running], [running], new Set())).toEqual([]);
    expect(historyEnds([box], [box], new Set())).toEqual([]);
  });

  it("names only icons that the icon set knows", () => {
    const src = codeOnly(read("components/SyncBanner.tsx"));
    const names = [...src.matchAll(/(?:name|icon)=\{?"([A-Za-z0-9]+)"/g), ...src.matchAll(/:\s*"([A-Z][A-Za-z0-9]+)",/g)].map((m) => m[1]);
    expect(names).toEqual(expect.arrayContaining(["CircleStop", "CheckCircle2", "AlertTriangle"]));
    for (const n of names) expect(isKnownIcon(n), n).toBe(true);
  });
});
