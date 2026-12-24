// WS-17 EM-T6d, part 1: the stage model and the import progress panel.
//
// Spec: `project-docs/specs/email_app_master_plan.md` §10.4.7, "EM-T6d",
// items 1, 4 to 7, 12 and 13. Part 1 is narrowed (orchestrator, 2026-10-02):
// the rules step, the drafting step and "Done" (items 8 to 11) wait for
// part 2, and the storage UI waits for EM-T6e.
//
// vitest here runs in the node environment and reads `*.test.ts` only. So a
// decision is run from `onboarding.ts`, the panel is drawn with
// `createElement` and `renderToStaticMarkup`, and the page's wiring is held
// by a source scan with the comments stripped.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isKnownIcon } from "@/lib/icons";

import { historySinceLine } from "../components/automation/ai-settings/HistoryTab";
import { OnboardingPanel } from "../components/OnboardingPanel";
import { RulesStepView } from "../components/OnboardingRulesStep";
import { SyncBanner } from "../components/SyncBanner";
import type { ProcessPastStatus } from "./api";
import { reconnectAction, shouldPollFirstSync } from "./connect";
import { useEmailStore } from "./emailStore";
import {
  AWAITING_RANGE_PHASE,
  IMPORT_PHASE_LINES,
  IMPORT_PROGRESS_LABEL,
  IMPORT_WAITING_DETAIL,
  SYNC_BANNER_LABEL,
  SYNC_BANNER_LINES,
  SYNC_BANNER_MAX_PERCENT,
  SYNC_BANNER_REGION,
  importPanelShows,
  importProgress,
  onboardingStage,
  rangeDonePercent,
  shortDate,
  RULES_STEP_COPY,
  sortingRow,
  syncBanners,
  type SyncBannerPhase,
} from "./onboarding";
import {
  SORT_REREAD_MAX,
  endRun,
  pastJobEnd,
  SWEEP_RECONNECT,
  sortEndLine,
  sortEndTone,
  sortEndOf,
  sortRunWatcher,
  sortSignInStep,
  type SortEnd,
} from "./sortRun";
import type { EmailAccount, RulesJob } from "./types";

const EMAIL_APP = join(__dirname, "..");

function read(rel: string): string {
  return readFileSync(join(EMAIL_APP, rel), { encoding: "utf-8" });
}

/** Source with `//` and block comments removed, so prose cannot pass a scan. */
function codeOnly(src: string): string {
  return src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) return walk(full);
    return /\.(tsx?|jsx?)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [full] : [];
  });
}

const DAY = 86_400_000;
// Noon, local time, so no time zone moves the day.
const NOW = new Date(2026, 9, 2, 12, 0, 0);
const daysAgo = (n: number) => new Date(NOW.getTime() - n * DAY).toISOString();

/** A new mailbox that EM-T6a connected with a range of 3 months. */
const IMPORTING: Partial<EmailAccount> = {
  importSince: daysAgo(90),
  onboardingDone: false,
  syncStatus: "syncing",
  initialSyncDone: false,
};

function panel(account: Partial<EmailAccount>): string {
  return renderToStaticMarkup(
    createElement(OnboardingPanel, {
      address: "ravi@contoso.test",
      progress: importProgress(account, { now: NOW, locale: "en-US" }),
    }),
  );
}

/** Every `role="progressbar"` element's attributes. */
function progressbars(markup: string): Record<string, string>[] {
  return [...markup.matchAll(/<div\b([^>]*role="progressbar"[^>]*)>/g)].map((m) => {
    const attrs: Record<string, string> = {};
    for (const a of m[1].matchAll(/([\w-]+)="([^"]*)"/g)) attrs[a[1]] = a[2];
    return attrs;
  });
}

describe("onboardingStage (item 1)", () => {
  it("is importing while the first import runs", () => {
    expect(onboardingStage(IMPORTING)).toBe("importing");
    expect(onboardingStage({ ...IMPORTING, syncStatus: "idle" })).toBe("importing");
    expect(onboardingStage({ ...IMPORTING, onboardingDone: undefined })).toBe("importing");
  });

  it("is null for a mailbox with no import_since, null or absent", () => {
    expect(onboardingStage({ ...IMPORTING, importSince: null })).toBeNull();
    expect(onboardingStage({ ...IMPORTING, importSince: undefined })).toBeNull();
  });

  it("is null when the member closed the setup", () => {
    expect(onboardingStage({ ...IMPORTING, onboardingDone: true })).toBeNull();
  });

  it("is null while sync_status is error, because the reconnect banner owns it", () => {
    expect(onboardingStage({ ...IMPORTING, syncStatus: "error" })).toBeNull();
  });

  it("is rules after the import (part 2), and null with no flag", () => {
    expect(onboardingStage({ ...IMPORTING, initialSyncDone: true })).toBe("rules");
    // Only an explicit false is a running import, and only an explicit true an ended one.
    expect(onboardingStage({ ...IMPORTING, initialSyncDone: undefined })).toBeNull();
  });
});

describe("email-storage-stage: the storage stage of EM-T6e (A7, D6)", () => {
  const MB = 1_048_576;
  // EM-T6c writes `initial_sync_done = true` with the phase `limit`.
  const FULL: Partial<EmailAccount> = {
    ...IMPORTING,
    syncStatus: "idle",
    initialSyncDone: true,
    importPhase: "limit",
    storedBytes: 512 * MB,
    storageLimitBytes: 500 * MB,
  };

  it.each([
    ["the phase limit at the limit", FULL, {}, "storage"],
    ["the meter exactly at the limit", { ...FULL, storedBytes: 500 * MB }, {}, "storage"],
    ["the phase limit under the limit (the gap of D2)", { ...FULL, storedBytes: 499 * MB }, {}, "rules"],
    ["a removal that went under the limit and ended the phase", { ...FULL, storedBytes: 120 * MB, importPhase: "done" }, {}, "rules"],
    ["'Keep it as it is'", FULL, { storageKept: true }, "rules"],
    ["the meter at the limit in the phase done", { ...FULL, importPhase: "done" }, {}, "rules"],
    ["a meter that has not run", { ...FULL, storedBytes: null }, {}, "rules"],
    ["a gateway with no limit", { ...FULL, storageLimitBytes: undefined }, {}, "rules"],
    ["a closed setup", { ...FULL, onboardingDone: true }, {}, null],
    ["a sync error, which the reconnect banner owns", { ...FULL, syncStatus: "error" }, {}, null],
    ["sync off", { ...FULL, syncEnabled: false }, {}, null],
    ["a mailbox from before EM-T6", { ...FULL, importSince: null }, {}, null],
  ] as const)("%s gives %s", (_name, account, opts, stage) => {
    expect(onboardingStage(account, opts)).toBe(stage);
  });

  it("never draws the import panel for a mailbox at the limit", () => {
    expect(importPanelShows(FULL)).toBe(false);
  });
});

describe("the progress with an estimate (item 4)", () => {
  const withEstimate = { ...IMPORTING, importPhase: "importing", importCount: 1240, importEstimate: 3100 };

  it("is import_count / import_estimate, with the count in the detail", () => {
    const v = importProgress(withEstimate, { now: NOW, locale: "en-US" });
    expect(v.basis).toBe("estimate");
    expect(v.percent).toBe(40);
    expect(v.detail).toBe("1,240 of about 3,100 messages");
  });

  it("draws a progressbar with aria-valuenow 40 and the detail", () => {
    const out = panel(withEstimate);
    const bars = progressbars(out);
    expect(bars).toHaveLength(1);
    expect(bars[0]["aria-valuenow"]).toBe("40");
    expect(bars[0]["aria-valuemin"]).toBe("0");
    expect(bars[0]["aria-valuemax"]).toBe("100");
    expect(bars[0]["aria-label"]).toBe(IMPORT_PROGRESS_LABEL);
    expect(out).toContain("1,240 of about 3,100 messages");
    expect(out).toContain("Connected as ravi@contoso.test");
  });

  it("stays at or under 100 when the count passes the estimate", () => {
    const v = importProgress({ ...withEstimate, importCount: 3300 }, { now: NOW, locale: "en-US" });
    expect(v.percent).toBe(100);
  });

  it("treats an estimate of 0 as no estimate", () => {
    const v = importProgress({ ...withEstimate, importEstimate: 0 }, { now: NOW, locale: "en-US" });
    expect(v.basis).toBe("range");
  });
});

describe("the progress with no estimate (items 4 and 5)", () => {
  const reached = new Date(2026, 8, 14, 12, 0, 0);
  const noEstimate = {
    ...IMPORTING,
    importPhase: "importing",
    importCount: 900,
    importEstimate: null,
    importReachedAt: reached.toISOString(),
  };

  it("is the share of the range done, with a 'back to' date", () => {
    const v = importProgress(noEstimate, { now: NOW });
    expect(v.basis).toBe("range");
    // 18 of the 90 days of the range are done.
    expect(v.percent).toBeCloseTo(20, 5);
    expect(v.detail).toBe("back to 14 Sep");
  });

  it("draws a progressbar whose value is the share of the range, and the date", () => {
    const out = panel(noEstimate);
    const bars = progressbars(out);
    expect(bars).toHaveLength(1);
    expect(bars[0]["aria-valuenow"]).toBe("20");
    expect(out).toContain("back to 14 Sep");
  });

  it("is 0 until the first batch lands", () => {
    const v = importProgress({ ...noEstimate, importReachedAt: null }, { now: NOW });
    expect(v.percent).toBe(0);
    expect(v.detail).toBe(IMPORT_WAITING_DETAIL);
    expect(rangeDonePercent({ importSince: daysAgo(30), importReachedAt: null }, NOW)).toBe(0);
  });

  it("stays between 0 and 100 for a bad or empty range", () => {
    expect(rangeDonePercent({ importSince: NOW.toISOString(), importReachedAt: daysAgo(1) }, NOW)).toBe(0);
    expect(rangeDonePercent({ importSince: daysAgo(30), importReachedAt: daysAgo(60) }, NOW)).toBe(100);
    expect(rangeDonePercent({ importSince: "not a date", importReachedAt: daysAgo(1) }, NOW)).toBe(0);
  });

  it("names the year of a date in another year", () => {
    expect(shortDate(new Date(2025, 11, 20, 12), NOW)).toBe("20 Dec 2025");
    expect(shortDate(new Date(2026, 0, 5, 12), NOW)).toBe("5 Jan");
  });
});

describe("the phase line, and never a spinner alone (item 6)", () => {
  it("reads the line of each phase", () => {
    expect(importProgress({ ...IMPORTING, importPhase: "counting" }, { now: NOW }).phaseLine).toBe(
      "Counting your mail",
    );
    expect(importProgress({ ...IMPORTING, importPhase: "importing" }, { now: NOW }).phaseLine).toBe(
      "Importing your mail, newest first",
    );
  });

  it("holds a progressbar while the phase is counting or importing", () => {
    for (const importPhase of ["counting", "importing"]) {
      const out = panel({ ...IMPORTING, importPhase });
      expect(progressbars(out)).toHaveLength(1);
      expect(out).toContain(importProgress({ ...IMPORTING, importPhase }, { now: NOW }).phaseLine);
      expect(out).not.toContain("animate-spin");
    }
  });

  it("the panel source draws no spinner", () => {
    const src = codeOnly(read("components/OnboardingPanel.tsx"));
    expect(src).not.toContain("animate-spin");
    expect(src).not.toContain("Loader2");
    expect(src).toMatch(/<ProgressBar\b/);
    expect(src).toMatch(/import ProgressBar from "@\/components\/ui\/ProgressBar"/);
  });

  it("draws on bg-card, where the empty track of the bar stays visible in light mode", () => {
    // Visual review, 2026-10-02: on the `bg-primary/5` tint the light-mode
    // track (`bg-muted`) had the same lightness as the panel and vanished.
    const out = panel({ ...IMPORTING, importPhase: "importing", importCount: 10, importEstimate: 100 });
    const section = out.match(/<section\b[^>]*class="([^"]*)"/)?.[1] ?? "";
    expect(section.split(/\s+/)).toContain("bg-card");
    expect(section).not.toMatch(/\bbg-primary\//);
    expect(section).not.toMatch(/\bbg-muted\b/);
  });

  it("only the phase line is a live region, so a poll does not speak each time", () => {
    const out = panel({ ...IMPORTING, importPhase: "importing", importCount: 10, importEstimate: 100 });
    const live = [...out.matchAll(/<[^>]*aria-live="polite"[^>]*>([^<]*)</g)].map((m) => m[1]);
    expect(live).toEqual([IMPORT_PHASE_LINES.importing]);
  });

  it("names only icons that exist, so none falls back to Zap", () => {
    const names = [...read("components/OnboardingPanel.tsx").matchAll(/name="([A-Za-z0-9]+)"/g)].map(
      (m) => m[1],
    );
    expect(names.length).toBeGreaterThan(0);
    for (const n of names) expect(isKnownIcon(n), n).toBe(true);
  });
});

describe("the degrade cases: a gateway before EM-T6a or EM-T6b (fix round 1, P2)", () => {
  // Orchestrator decision: the progress panel draws only when the gateway
  // sends `import_phase` (EM-T6b), because a bar held at 0% is not true.
  // Since EM-S9 no panel and no FirstSyncBanner draws then.

  it("with no import_since (before EM-T6a), the stage is null and no panel draws", () => {
    const old = { syncStatus: "syncing", initialSyncDone: false };
    expect(onboardingStage(old)).toBeNull();
    expect(importPanelShows(old)).toBe(false);
    // A phase without a range is not a guided mailbox either.
    expect(importPanelShows({ ...old, importPhase: "importing" })).toBe(false);
  });

  it("with import_since and no import_phase (EM-T6a only), the stage is importing and no panel draws", () => {
    const t6aOnly = { importSince: daysAgo(30), onboardingDone: false, initialSyncDone: false };
    expect(onboardingStage(t6aOnly)).toBe("importing");
    expect(importPanelShows(t6aOnly)).toBe(false);
    expect(importPanelShows({ ...t6aOnly, importPhase: null })).toBe(false);
    expect(importPanelShows({ ...t6aOnly, importPhase: "" })).toBe(false);
  });

  it("with import_phase (EM-T6b), the progress panel draws", () => {
    for (const importPhase of ["counting", "importing"]) {
      expect(importPanelShows({ ...IMPORTING, importPhase }), importPhase).toBe(true);
    }
  });

  it("an error, a closed setup or a finished import never draws the panel", () => {
    const withPhase = { ...IMPORTING, importPhase: "importing" };
    expect(importPanelShows({ ...withPhase, syncStatus: "error" })).toBe(false);
    expect(importPanelShows({ ...withPhase, onboardingDone: true })).toBe(false);
    expect(importPanelShows({ ...withPhase, initialSyncDone: true })).toBe(false);
  });

  it("a phase this UI does not know draws the plain line, with no order claimed", () => {
    const v = importProgress({ ...IMPORTING, importPhase: "something-new" }, { now: NOW });
    expect(v.phaseLine).toBe(IMPORT_PHASE_LINES.unknown);
    expect(v.phaseLine).not.toContain("newest first");
  });
});

describe("the account API carries the fields (items 4 and 7)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  async function listWith(row: Record<string, unknown>): Promise<EmailAccount> {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify([row]), { status: 200 })),
    );
    const api = await import("./api");
    const [account] = await api.listEmailAccounts();
    return account;
  }

  const base = { id: "a1", provider: "microsoft", email_address: "ravi@contoso.test" };

  it("maps the six fields of EM-T6a and EM-T6b", async () => {
    const a = await listWith({
      ...base,
      initial_sync_done: false,
      import_since: "2026-07-04T12:00:00Z",
      onboarding_done: false,
      import_reached_at: "2026-09-14T12:00:00Z",
      import_phase: "importing",
      import_count: 1240,
      import_estimate: 3100,
    });
    expect(a.importSince).toBe("2026-07-04T12:00:00Z");
    expect(a.onboardingDone).toBe(false);
    expect(a.importReachedAt).toBe("2026-09-14T12:00:00Z");
    expect(a.importPhase).toBe("importing");
    expect(a.importCount).toBe(1240);
    expect(a.importEstimate).toBe(3100);
  });

  it("leaves each field absent when the gateway sends none", async () => {
    const a = await listWith({ ...base, initial_sync_done: false });
    for (const k of [
      "importSince",
      "onboardingDone",
      "importReachedAt",
      "importPhase",
      "importCount",
      "importEstimate",
    ] as const) {
      expect(a[k], k).toBeUndefined();
    }
    expect(onboardingStage(a)).toBeNull();
  });

  it("keeps a null as null, and drops a value of the wrong type", async () => {
    const a = await listWith({ ...base, import_since: null, import_estimate: null, import_count: "12" });
    expect(a.importSince).toBeNull();
    expect(a.importEstimate).toBeNull();
    expect(a.importCount).toBeUndefined();
  });
});

describe("the page draws the panel for the mailbox in view (items 7 and 12, EM-S9)", () => {
  const PAGE = codeOnly(read("page.tsx"));

  it("draws the panel for the mailbox in view only, and only for progress", () => {
    // EM-S9: the panel is the detail of the mailbox in view. The sync banner
    // names each other import, so no FirstSyncBanner is left.
    expect(PAGE).toContain(
      "!viewAll && selectedAccount && importPanelShows(selectedAccount) ? selectedAccount : null;",
    );
    expect(PAGE).toMatch(/\{importPanelAccount && \(\s*<OnboardingPanel\s+key=\{importPanelAccount\.id\}/);
    expect(PAGE.match(/<OnboardingPanel\b/g)).toHaveLength(1);
    expect(PAGE).not.toMatch(/FirstSyncBanner/);
    // One decision: the page does not test the phase itself. The panel comes
    // from importPanelShows, and the page reads the stage once, for the
    // storage step of EM-T6e and the rules step of part 2.
    expect(PAGE).not.toMatch(/importPhase/);
    expect(PAGE.match(/onboardingStage\(/g)).toEqual(["onboardingStage("]);
    expect(PAGE).toContain(
      "onboardingStage(selectedAccount, { storageKept: storageKept.includes(selectedAccount.id) })",
    );
    expect(PAGE).toContain('selectedAccount && setupStage === "rules"');
    expect(PAGE).toContain('selectedAccount && setupStage === "storage"');
    expect(PAGE).toContain("progress={importProgress(importPanelAccount, { now: new Date() })}");
  });

  it("sits in the mail pane after the reconnect banner, and not in a modal", () => {
    const panelAt = PAGE.indexOf("<OnboardingPanel");
    expect(panelAt).toBeGreaterThan(PAGE.indexOf("Reconnect Outlook"));
    expect(panelAt).toBeLessThan(PAGE.indexOf("<EmailToolbar />"));
    expect(codeOnly(read("components/OnboardingPanel.tsx"))).not.toMatch(/Modal|fixed inset-0/);
  });

  it("reads the progress through the first-sync poll, with no endpoint of its own", () => {
    expect(PAGE).toContain("setInterval(tick, FIRST_SYNC_POLL_MS)");
    expect(PAGE).toContain("refresh: refreshAccounts,");
    const files = [read("components/OnboardingPanel.tsx"), read("lib/onboarding.ts")].map(codeOnly);
    for (const f of files) {
      expect(f).not.toMatch(/fetch\(|EventSource|\/api\//);
    }
  });
});

describe("copy that promises a year goes (item 13)", () => {
  it("no copy in app/email says that the first sync fetches a year", () => {
    const claim = /\b(first|initial) sync\b[\s\S]{0,120}?\b(one year|a year|1 year|365 days)\b/i;
    const offenders = walk(EMAIL_APP).filter((f) => claim.test(readFileSync(f, { encoding: "utf-8" })));
    expect(offenders).toEqual([]);
  });

  it("no choice of Process past emails reaches further than 6 months", () => {
    const src = codeOnly(read("components/automation/ai-settings/RulesTab.tsx"));
    const block = src.match(/const PAST_PRESETS[^=]*=\s*\[([\s\S]*?)\];/);
    expect(block).not.toBeNull();
    const presets = [...block![1].matchAll(/label:\s*"([^"]+)",\s*days:\s*(\d+)/g)].map((m) => ({
      label: m[1],
      days: Number(m[2]),
    }));
    expect(presets.length).toBeGreaterThan(0);
    // A month is 30 days, the rule of the gateway's import window (EM-T6a).
    expect(Math.max(...presets.map((p) => p.days))).toBeLessThanOrEqual(180);
    expect(presets.map((p) => p.label)).not.toContain("Last year");
    expect(presets[presets.length - 1]).toEqual({ label: "Last 6 months", days: 180 });
  });
});

// ── EM-S9: the sync banner in the header (§14.4.6, §14.6.9, D-EM-58) ───────

describe("email-sync-banner: syncBanners", () => {
  type Box = Partial<EmailAccount> & Pick<EmailAccount, "id" | "emailAddress">;
  const box = (id: string, extra: Partial<EmailAccount> = {}): Box => ({
    id,
    emailAddress: `${id}@contoso.test`,
    displayLabel: id.toUpperCase(),
    colorSlot: 1,
    ...IMPORTING,
    importPhase: "importing",
    importCount: 1240,
    importEstimate: 3100,
    ...extra,
  });
  const rowsOf = (accounts: Box[], inView: string | null = null) =>
    syncBanners(accounts, inView, { locale: "en-US" });

  it.each([
    ["the first import, counting", { importPhase: "counting" }, "counting"],
    ["the first import, importing", { importPhase: "importing" }, "importing"],
    ["a Resync (EM-S9b)", { importPhase: "resyncing", initialSyncDone: true }, "resyncing"],
    ["a Resync of a mailbox from before EM-T6", { importPhase: "resyncing", initialSyncDone: true, importSince: null }, "resyncing"],
    ["an import that ended", { importPhase: "done", initialSyncDone: true }, null],
    ["an import that the limit stopped", { importPhase: "limit", initialSyncDone: true }, null],
    ["a stale phase after the end", { importPhase: "importing", initialSyncDone: true }, null],
    ["a first sync with a NULL phase, before the scheduler writes one (D-EM-58)", { importPhase: null }, "starting"],
    ["a first sync with no phase field", { importPhase: undefined }, "starting"],
    ["a first sync of a mailbox from before EM-T6", { importPhase: null, importSince: null }, "starting"],
    ["a mailbox that waits for its range (EM-S6)", { importPhase: "awaiting_range" }, null],
    ["a phase this UI does not know", { importPhase: "something-new" }, null],
    ["a NULL phase with a sync error", { importPhase: null, syncStatus: "error" }, null],
    ["a NULL phase with sync off", { importPhase: null, syncEnabled: false }, null],
    ["a NULL phase after the end", { importPhase: null, initialSyncDone: true }, null],
    ["a sync error, which the reconnect banner owns", { syncStatus: "error" }, null],
    ["a Resync with a sync error", { importPhase: "resyncing", initialSyncDone: true, syncStatus: "error" }, null],
    ["sync off", { syncEnabled: false }, null],
  ] as const)("%s gives the phase %s", (_name, extra, phase) => {
    const rows = rowsOf([box("a", extra as Partial<EmailAccount>)]);
    if (phase === null) {
      expect(rows).toEqual([]);
    } else {
      expect(rows.map((r) => [r.account.id, r.phase, r.line])).toEqual([["a", phase, SYNC_BANNER_LINES[phase]]]);
    }
  });

  it("guards awaiting_range by name, before any arm that gives a row", () => {
    // An unknown phase gives no row today as well, so the behaviour alone
    // cannot tell that the guard is there. EM-S6 adds `awaiting_range`, and
    // a later widening of the fall-through must not draw "Starting sync" for
    // a mailbox that waits for its range. So the guard is pinned in the source.
    expect(AWAITING_RANGE_PHASE).toBe("awaiting_range");
    const src = codeOnly(read("lib/onboarding.ts"));
    const body = src.slice(src.indexOf("function bannerPhase("), src.indexOf("export function syncBanners"));
    const guard = body.indexOf("if (phase === AWAITING_RANGE_PHASE) return null;");
    expect(guard).toBeGreaterThan(-1);
    for (const arm of ['return "resyncing";', 'return "starting";', "return phase;"]) {
      expect(body.indexOf(arm), arm).toBeGreaterThan(guard);
    }
  });

  it("reads 'Starting sync' with no bar and no count before the first phase", () => {
    // The fixture carries a count and an estimate. With no phase, neither is true yet.
    const [row] = rowsOf([box("a", { importPhase: null })]);
    expect(row.line).toBe("Starting sync");
    expect(row.percent).toBeNull();
    expect(row.detail).toBe("");
  });

  it("shows the percent of the estimate, with the count in the detail", () => {
    const [row] = rowsOf([box("a")]);
    expect(row.percent).toBe(40);
    expect(row.detail).toBe("1,240 of about 3,100 messages");
  });

  it("caps the percent at 99 until the phase ends", () => {
    expect(SYNC_BANNER_MAX_PERCENT).toBe(99);
    for (const importCount of [3099, 3100, 3400, 9_999_999]) {
      expect(rowsOf([box("a", { importCount })])[0].percent, String(importCount)).toBe(99);
    }
    expect(rowsOf([box("a", { importCount: 0 })])[0].percent).toBe(0);
    expect(rowsOf([box("a", { importCount: null })])[0].percent).toBe(0);
  });

  it("shows the count when there is no estimate", () => {
    for (const importEstimate of [null, undefined, 0]) {
      const [row] = rowsOf([box("a", { importEstimate })]);
      expect(row.percent).toBeNull();
      expect(row.detail).toBe("1,240 messages so far");
    }
    expect(rowsOf([box("a", { importEstimate: null, importCount: 1 })])[0].detail).toBe("1 message so far");
    expect(rowsOf([box("a", { importEstimate: null, importCount: 0 })])[0].detail).toBe("Starting");
    expect(rowsOf([box("a", { importEstimate: null, importCount: null })])[0].detail).toBe("Starting");
  });

  it("shows a mailbox out of view, in the order of the list", () => {
    const accounts = [box("a"), box("b", { initialSyncDone: true, importPhase: "done" }), box("c"), box("d")];
    // All inboxes: no mailbox in view, so each import draws a row.
    expect(rowsOf(accounts).map((r) => r.account.id)).toEqual(["a", "c", "d"]);
    // In the view of mailbox b, whose import ended, a, c and d still draw.
    expect(rowsOf(accounts, "b").map((r) => r.account.id)).toEqual(["a", "c", "d"]);
  });

  it("leaves out the mailbox in view while its import panel shows, and only then", () => {
    const accounts = [box("a"), box("c")];
    expect(importPanelShows(accounts[1])).toBe(true);
    expect(rowsOf(accounts, "c").map((r) => r.account.id)).toEqual(["a"]);
    // No range (a mailbox from before EM-T6): no panel, so the row stays.
    const old = [box("a"), box("c", { importSince: null })];
    expect(importPanelShows(old[1])).toBe(false);
    expect(rowsOf(old, "c").map((r) => r.account.id)).toEqual(["a", "c"]);
    // A Resync of the mailbox in view: no panel, so the row stays.
    const resync = [box("c", { importPhase: "resyncing", initialSyncDone: true })];
    expect(rowsOf(resync, "c").map((r) => r.account.id)).toEqual(["c"]);
  });

  it("removes the row when the phase ends", () => {
    const running = box("a");
    expect(rowsOf([running])).toHaveLength(1);
    expect(rowsOf([{ ...running, initialSyncDone: true, importPhase: "done" }])).toEqual([]);
    expect(rowsOf([{ ...running, initialSyncDone: true, importPhase: "limit" }])).toEqual([]);
  });
});

describe("email-sync-banner-polls: every row keeps the page polling", () => {
  // A row that the poll does not refresh freezes on screen. The page polls
  // while `shouldPollFirstSync(accounts)` is true, so each account that
  // `syncBanners` gives a row for must make it true.
  const running: Partial<EmailAccount> = {
    ...IMPORTING,
    syncEnabled: true,
    importCount: 10,
    importEstimate: 100,
  };
  const FIRST_IMPORT: ReadonlyArray<readonly [SyncBannerPhase, Partial<EmailAccount>]> = [
    ["starting", { ...running, importPhase: null }],
    ["counting", { ...running, importPhase: "counting" }],
    ["importing", { ...running, importPhase: "importing" }],
  ];
  const RESYNC: Partial<EmailAccount> = { ...running, initialSyncDone: true, importPhase: "resyncing" };
  // HIST-3 (task 5264): the run of older mail after an extend.
  const HISTORY: Partial<EmailAccount> = { ...running, initialSyncDone: true, importPhase: "history", importEstimate: null };

  const rowPhase = (account: Partial<EmailAccount>) => syncBanners([{ ...account, id: "a" }])[0]?.phase;

  it("the page gates its poll on shouldPollFirstSync", () => {
    const PAGE = codeOnly(read("page.tsx"));
    expect(PAGE).toContain("const firstSyncPending = shouldPollFirstSync(accounts);");
    // HIST-3 (task 5264): a run of older mail polls too.
    // EM-S11: a run of the rules polls too.
    expect(PAGE).toMatch(/if \(!firstSyncPending && !historyPending && !sortingPending\) return;/);
    expect(PAGE).toContain("const sortingPending = sweepAwaited || accounts.some((a) => a.rulesJob || a.sweepJob);");
    expect(PAGE).toContain("const historyPending = accounts.some(historyRunning);");
  });

  it("names a case for every phase that gives a row", () => {
    // EM-S11: a run of the rules gives the `sorting` row.
    const SORTING: Partial<EmailAccount> = {
      initialSyncDone: true,
      rulesJob: { phase: "processing", processed: 1, total: 2 },
    };
    // EM-S11b: a cleaner sweep gives the `cleaning` row.
    const CLEANING: Partial<EmailAccount> = {
      initialSyncDone: true,
      sweepJob: { phase: "processing", processed: 1, total: 0 },
    };
    const covered = [
      ...FIRST_IMPORT.map(([p]) => p),
      rowPhase(RESYNC),
      rowPhase(HISTORY),
      rowPhase(SORTING),
      rowPhase(CLEANING),
    ].sort();
    expect(covered).toEqual(Object.keys(SYNC_BANNER_LINES).sort());
  });

  it.each(FIRST_IMPORT)("a first import in the phase %s gives a row and polls", (phase, account) => {
    expect(rowPhase(account)).toBe(phase);
    expect(shouldPollFirstSync([account])).toBe(true);
  });

  // ⚠️ A KNOWN GAP, not a skip. `isFirstSyncPending` needs `initialSyncDone`
  // false, and a Resync keeps it true, so a `resyncing` row does not refresh.
  // EM-S9b widens the poll to "a row shows" (§14.6.9b item 5). `it.fails`
  // runs the test and passes only while it fails. When EM-S9b widens the
  // poll, this goes red, and EM-S9b changes `it.fails` to `it`.
  it.fails("a Resync gives a row and polls (fails until EM-S9b, §14.6.9b item 5)", () => {
    expect(rowPhase(RESYNC)).toBe("resyncing");
    expect(shouldPollFirstSync([RESYNC])).toBe(true);
  });
});

describe("email-sync-banner: the row on screen", () => {
  type Row = Pick<EmailAccount, "id" | "emailAddress"> & Partial<EmailAccount>;
  const a: Row = {
    id: "a",
    emailAddress: "vj@fracktal.in",
    displayLabel: "Fracktal",
    colorSlot: 2,
    initialSyncDone: false,
    importPhase: "importing",
    importCount: 1240,
    importEstimate: 3100,
  };
  const b: Row = { ...a, id: "b", emailAddress: "ravi@contoso.test", displayLabel: "Contoso", importEstimate: null };
  const draw = (accounts: Row[]) =>
    renderToStaticMarkup(createElement(SyncBanner, { rows: syncBanners(accounts, null, { locale: "en-US" }) }));

  it("draws one row for each mailbox, with its chip, and a percent or a count", () => {
    const out = draw([a, b]);
    expect(out.match(/data-sync-row="/g)).toHaveLength(2);
    expect(out).toContain(`aria-label="${SYNC_BANNER_REGION}"`);
    expect(out).toContain('aria-label="Mailbox Fracktal, vj@fracktal.in"');
    expect(out).toContain('aria-label="Mailbox Contoso, ravi@contoso.test"');
    // a has an estimate: a bar at 40%. b has none: the count, and no bar.
    const bars = progressbars(out);
    expect(bars).toHaveLength(1);
    expect(bars[0]["aria-valuenow"]).toBe("40");
    expect(bars[0]["aria-label"]).toBe(`${SYNC_BANNER_LABEL}, vj@fracktal.in`);
    expect(out).toContain("1,240 of about 3,100 messages");
    expect(out).toContain("1,240 messages so far");
  });

  it("draws the bar at 99 for a count past the estimate", () => {
    const bars = progressbars(draw([{ ...a, importCount: 5000 }]));
    expect(bars[0]["aria-valuenow"]).toBe("99");
  });

  it("only the phase line of each row is a status region, so a poll does not speak each count", () => {
    const out = draw([a, b]);
    // The whole text of each status element, its hidden address included.
    const regions = [...out.matchAll(/<p\b[^>]*role="status"[^>]*>([\s\S]*?)<\/p>/g)].map((m) => m[1]);
    const live = regions.map((html) => html.replace(/<[^>]+>/g, ""));
    // A screen reader hears the mailbox, then the phase, and never the count.
    expect(live).toEqual([
      `vj@fracktal.in: ${SYNC_BANNER_LINES.importing}`,
      `ravi@contoso.test: ${SYNC_BANNER_LINES.importing}`,
    ]);
    for (const text of live) expect(text).not.toMatch(/\d{2,}|messages|%/);
    // The address is hidden from the eye with the design system's own utility.
    expect(regions[0]).toContain('<span class="sr-only">vj@fracktal.in: </span>');
    expect(out.match(/role="status"/g)).toHaveLength(2);
  });

  it("draws nothing when no import runs", () => {
    expect(draw([{ ...a, initialSyncDone: true, importPhase: "done" }])).toBe("");
  });

  it("draws 'Starting sync' with the chip, and no bar and no count, before the first phase", () => {
    const out = draw([{ ...a, importPhase: null }]);
    expect(out.match(/data-sync-row="/g)).toHaveLength(1);
    expect(out).toContain('aria-label="Mailbox Fracktal, vj@fracktal.in"');
    expect(out).toContain(">Starting sync<");
    expect(progressbars(out)).toEqual([]);
    expect(out).not.toMatch(/messages|%/);
  });

  it("uses the primitives and the tokens, and no colour of its own", () => {
    const src = codeOnly(read("components/SyncBanner.tsx"));
    expect(src).toMatch(/import ProgressBar from "@\/components\/ui\/ProgressBar"/);
    expect(src).toMatch(/<ProgressBar\b/);
    expect(src).toMatch(/<MailboxChip\b/);
    expect(src).not.toMatch(/<button\b|<input\b|<select\b/);
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\b(rgb|hsl)a?\(|text-white|bg-black/);
    // `bg-card`: the empty track of the bar stays visible in light mode.
    expect(src).toContain("bg-card");
    expect(src).not.toMatch(/\bbg-primary\//);
    expect(src).not.toMatch(/fetch\(|EventSource|\/api\//);
    const names = [...src.matchAll(/name="([A-Za-z0-9]+)"/g)].map((m) => m[1]);
    expect(names.length).toBeGreaterThan(0);
    for (const n of names) expect(isKnownIcon(n), n).toBe(true);
  });

  it("sits under the header on the page, and FirstSyncBanner is gone", () => {
    const PAGE = codeOnly(read("page.tsx"));
    expect(PAGE).toContain(
      "const syncRows = syncBanners(accounts, importPanelAccount?.id ?? null, { rulesStep: rulesStepFor });",
    );
    expect(PAGE.match(/<SyncBanner\b/g)).toHaveLength(1);
    // HIST-3 (task 5264) adds Stop and the end rows of a run of older mail.
    expect(PAGE).toMatch(/<SyncBanner\s+rows=\{syncRows\}/);
    const at = PAGE.indexOf("<SyncBanner");
    // Below the reconnect banner, which wins attention for a failed mailbox.
    const reconnect = PAGE.indexOf("{action.label}");
    expect(reconnect).toBeGreaterThan(-1);
    expect(at).toBeGreaterThan(reconnect);
    expect(at).toBeLessThan(PAGE.indexOf("<StorageNotice"));
    expect(at).toBeLessThan(PAGE.indexOf("<OnboardingPanel"));
    expect(at).toBeLessThan(PAGE.indexOf("<EmailToolbar />"));
    // The poll of the first sync stays as it was (§14.6.9).
    expect(PAGE).toContain("const firstSyncPending = shouldPollFirstSync(accounts);");
    const files = walk(EMAIL_APP).map((f) => f.replace(/\\/g, "/"));
    expect(files.some((f) => f.endsWith("components/FirstSyncBanner.tsx"))).toBe(false);
    expect(files.filter((f) => /FirstSyncBanner/.test(codeOnly(readFileSync(f, { encoding: "utf-8" }))))).toEqual([]);
  });
});

// ── EM-S11 (D-EM-73, §14.4.6b): the run of the rules in the banner ──────────

/** A mailbox of a member of Contoso whose first import is over. */
function contoso(id: string, extra: Partial<EmailAccount> = {}): EmailAccount {
  return {
    id,
    provider: "imap",
    emailAddress: `${id}@contoso.example`,
    label: id,
    unreadCount: 0,
    syncEnabled: true,
    initialSyncDone: true,
    ...extra,
  };
}

const job = (processed: number, total: number, phase: RulesJob["phase"] = "processing"): RulesJob => ({
  phase,
  processed,
  total,
});

describe("email-sorting-row: a run of the rules in the sync banner", () => {
  const rowsOf = (accounts: EmailAccount[], opts: { rulesStep?: string } = {}) =>
    syncBanners(accounts, null, { locale: "en-US", ...opts });

  it("a running run gives a sorting row with its count", () => {
    const [row] = rowsOf([contoso("a", { rulesJob: job(340, 900) })]);
    expect([row.phase, row.line, row.detail, row.percent]).toEqual([
      "sorting",
      "Sorting with your rules",
      "340 of 900 emails",
      37,
    ]);
  });

  it("downloading reads its own line, with no bar and no count", () => {
    const [row] = rowsOf([contoso("a", { rulesJob: job(0, 120, "downloading") })]);
    expect([row.line, row.percent, row.detail]).toEqual(["Getting older mail to sort", null, ""]);
  });

  it("one email is singular, an unknown total has no bar, and 100% waits for the end", () => {
    expect(rowsOf([contoso("a", { rulesJob: job(0, 1) })])[0].detail).toBe("0 of 1 email");
    const [none] = rowsOf([contoso("a", { rulesJob: job(0, 0) })]);
    expect([none.percent, none.detail]).toEqual([null, ""]);
    expect(rowsOf([contoso("a", { rulesJob: job(900, 900) })])[0].percent).toBe(SYNC_BANNER_MAX_PERCENT);
  });

  it("a mailbox with no run, which is what a test run sends, has no row", () => {
    expect(rowsOf([contoso("a")])).toEqual([]);
  });

  it.each([
    { initialSyncDone: false, importPhase: "importing" },
    { importPhase: "resyncing" },
    { importPhase: "history" },
  ] as Partial<EmailAccount>[])("an import or a Resync row wins: %o", (extra) => {
    const rows = rowsOf([contoso("a", { ...extra, rulesJob: job(1, 2) })]);
    expect(rows).toHaveLength(1);
    expect(rows[0].phase).not.toBe("sorting");
    expect(sortingRow(contoso("a", { ...extra, rulesJob: job(1, 2) }))).toBeNull();
  });

  it("two mailboxes give two rows", () => {
    const rows = rowsOf([contoso("a", { rulesJob: job(1, 2) }), contoso("b", { rulesJob: job(3, 4) })]);
    expect(rows.map((r) => r.account.id)).toEqual(["a", "b"]);
  });

  it("the header leaves out the mailbox of the rules step, which draws the same count", () => {
    const a = contoso("a", { rulesJob: job(340, 900) });
    const b = contoso("b", { rulesJob: job(1, 2) });
    expect(rowsOf([a, b], { rulesStep: "a" }).map((r) => r.account.id)).toEqual(["b"]);
    const row = sortingRow(a, { locale: "en-US" });
    expect(row?.detail).toBe("340 of 900 emails");
    const html = renderToStaticMarkup(
      createElement(RulesStepView, {
        phase: "ready",
        installed: 0,
        installedNone: false,
        busy: null,
        error: null,
        replyRule: true,
        draft: { state: "loading" },
        settingsBusy: false,
        pastFrom: "2026-01-01",
        sort: { state: "running" },
        sorting: row,
        onRecommended: () => {},
        onChooseOwn: () => {},
        onSkip: () => {},
        onProcessPast: () => {},
        onDraftChange: () => {},
        onInsights: () => {},
        onDone: () => {},
      }),
    );
    expect(html).toContain("340 of 900 emails");
    expect(html).toContain("Sorting with your rules");
    expect(html).toContain('role="progressbar"');
    expect(html).not.toContain("Sort my imported mail");
    expect(html).not.toContain(RULES_STEP_COPY.sortRunning);
  });
});

describe("email-sorting-end: how a run ended", () => {
  const last = job(340, 900);
  const line = (status: Partial<ProcessPastStatus> | undefined, seen: RulesJob = last) => {
    const end = sortEndOf(status, seen);
    return end && end !== "running" ? sortEndLine(end, { locale: "en-US" }) : end;
  };

  it("done names the count and the matched mail, never a count of moved mail", () => {
    expect(line({ status: "done", processed: 900, total: 900, applied: 312 })).toBe(
      "Sorted 900 emails. Your rules matched 312.",
    );
    expect(line({ status: "done", processed: 1, total: 1, applied: 0 })).toBe("Sorted 1 email. Your rules matched none.");
  });

  it("done with mail that the AI could not decide says so", () => {
    expect(line({ status: "done", processed: 890, total: 900, applied: 3 })).toBe(
      "Sorted 890 emails. Your rules matched 3. 10 emails could not be sorted. Run it again in AI settings.",
    );
    expect(line({ status: "done", processed: 0, total: 9 })).toBe(
      "Sorting stopped: the AI was not available. Run it again in AI settings.",
    );
    expect(line({ status: "done", processed: 0, total: 0 })).toBe("No email needed sorting.");
  });

  it("an error reads the plain cause, never the raw error", () => {
    expect(line({ status: "error", error: "ConnectError a@contoso.example", error_cause: "your mailbox sign-in failed" }))
      .toBe("Sorting stopped: your mailbox sign-in failed. Run it again in AI settings.");
    expect(line({ status: "error", error: "ConnectError a@contoso.example" })).toBe(
      "Sorting stopped: something went wrong while it ran. Run it again in AI settings.",
    );
  });

  it("running then idle, or an empty answer, gives the stop line", () => {
    const stopped =
      "Sorting stopped at 340 of 900. Run it again in AI settings. It skips the mail that is already sorted.";
    expect(line({ status: "idle" })).toBe(stopped);
    expect(line(undefined)).toBe(stopped);
  });

  it("a stop with no known total names no count", () => {
    expect(line({ status: "idle" }, job(0, 50, "downloading"))).toBe(
      "Sorting stopped. Run it again in AI settings. It skips the mail that is already sorted.",
    );
    expect(line({ status: "idle" }, job(0, 0))).toContain("Sorting stopped. Run");
  });

  it("a test run that took the tracker proves nothing", () => {
    expect(sortEndOf({ status: "running", dry_run: true }, last)).toBeNull();
    expect(sortEndOf({ status: "done", dry_run: true, processed: 5 }, last)).toBeNull();
    expect(sortEndOf({ status: "running" }, last)).toBe("running");
  });
});

describe("email-sorting-watch: the one read at the end", () => {
  const DONE: Partial<ProcessPastStatus> = { status: "done", processed: 2, total: 2, applied: 1 };

  function watch(answers: Array<Partial<ProcessPastStatus> | Error>, atMount?: EmailAccount[]) {
    let ends: ReadonlyMap<string, unknown> = new Map();
    const status = vi.fn<(id: string, run: string) => Promise<Partial<ProcessPastStatus>>>(async () => {
      const next = answers.shift() ?? { status: "idle" as const };
      if (next instanceof Error) throw next;
      return next;
    });
    const reread = vi.fn();
    const watcher = sortRunWatcher({ status, reread, emit: (e) => (ends = e), atMount });
    // A rules end reads as its mailbox. A sweep end keeps its `:sweep`.
    return { watcher, status, reread, ends: () => [...ends.keys()].map((k) => k.replace(/:rules$/, "")) };
  }
  const settled = () => new Promise((done) => setTimeout(done, 0));
  const on = [contoso("a", { rulesJob: job(1, 2) })];
  const off = [contoso("a")];

  it("reads the status once, when the run leaves the list", async () => {
    const w = watch([DONE]);
    w.watcher.observe(on);
    w.watcher.observe(on);
    expect(w.status).not.toHaveBeenCalled();
    w.watcher.observe(off);
    w.watcher.observe(off);
    await settled();
    expect(w.status).toHaveBeenCalledTimes(1);
    expect(w.ends()).toEqual(["a"]);
  });

  it("a page that opens after the run is over reads nothing and shows no line", async () => {
    const w = watch([DONE]);
    w.watcher.observe(off);
    await settled();
    expect(w.status).not.toHaveBeenCalled();
    expect(w.ends()).toEqual([]);
  });

  it("a failed read claims no end, after two more tries", async () => {
    vi.useFakeTimers();
    try {
      const down = new Error("offline");
      const w = watch([down, down, down]);
      w.watcher.observe(on);
      w.watcher.observe(off);
      await vi.runAllTimersAsync();
      expect(w.status).toHaveBeenCalledTimes(3);
      expect(w.ends()).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("stop clears the retry timer, so no read runs after the page left", async () => {
    vi.useFakeTimers();
    try {
      const w = watch([new Error("offline"), DONE]);
      w.watcher.observe(on);
      w.watcher.observe(off);
      await vi.advanceTimersByTimeAsync(0);
      expect(vi.getTimerCount()).toBe(1);
      w.watcher.stop();
      expect(vi.getTimerCount()).toBe(0);
      await vi.runAllTimersAsync();
      expect(w.status).toHaveBeenCalledTimes(1);
      expect(w.ends()).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("the list that the store held at the mount starts no watch", async () => {
    const w = watch([DONE], on);
    w.watcher.observe(on);
    w.watcher.observe(off);
    await settled();
    expect(w.status).not.toHaveBeenCalled();
    expect(w.ends()).toEqual([]);
  });

  it("asks for the list at most SORT_REREAD_MAX times for one run, and a new run counts again", async () => {
    const w = watch(Array.from({ length: 20 }, () => ({ status: "running" as const })));
    w.watcher.observe(on);
    const leave = async () => {
      for (let i = 0; i < SORT_REREAD_MAX + 3; i++) {
        w.watcher.observe([contoso("a")]);
        await settled();
      }
    };
    await leave();
    expect(w.reread).toHaveBeenCalledTimes(SORT_REREAD_MAX);
    expect(w.ends()).toEqual([]);
    w.watcher.observe([contoso("a", { rulesJob: job(0, 2) })]);
    await leave();
    expect(w.reread).toHaveBeenCalledTimes(2 * SORT_REREAD_MAX);
  });

  it("a PATCH answer about one mailbox keeps the run that the store holds", () => {
    useEmailStore.setState({ accounts: [contoso("a", { rulesJob: job(1, 2) }), contoso("b")] });
    useEmailStore.getState().replaceAccount(contoso("a", { label: "Renamed" }));
    const [a, b] = useEmailStore.getState().accounts;
    expect([a.label, a.rulesJob]).toEqual(["Renamed", job(1, 2)]);
    expect(b.rulesJob).toBeUndefined();
    useEmailStore.setState({ accounts: [] });
  });

  it("a second run drops the old line, and a late answer about the first too", async () => {
    const w = watch([DONE, DONE]);
    w.watcher.observe(on);
    w.watcher.observe(off);
    await settled();
    w.watcher.observe(on);
    expect(w.ends()).toEqual([]);
    w.watcher.observe(off);
    // The next run starts before the answer lands.
    w.watcher.observe(on);
    await settled();
    expect(w.ends()).toEqual([]);
  });

  it("a closed line stays closed", async () => {
    const w = watch([DONE]);
    w.watcher.observe(on);
    w.watcher.observe(off);
    await settled();
    w.watcher.dismiss("a");
    w.watcher.observe(off);
    await settled();
    expect(w.ends()).toEqual([]);
  });

  it("a `running` answer reads the mailboxes again and claims no end", async () => {
    const w = watch([{ status: "running" }, DONE]);
    w.watcher.observe(on);
    w.watcher.observe(off);
    await settled();
    expect(w.reread).toHaveBeenCalledTimes(1);
    expect(w.ends()).toEqual([]);
    w.watcher.observe([contoso("a")]);
    await settled();
    expect(w.ends()).toEqual(["a"]);
  });

  it("a mailbox that left the list takes its line with it", async () => {
    const w = watch([DONE]);
    w.watcher.observe(on);
    w.watcher.observe(off);
    await settled();
    w.watcher.observe([]);
    expect(w.ends()).toEqual([]);
  });
});

describe("email-sorting-two-surfaces: AI settings reads the same end model", () => {
  const applied = (extra: Partial<ProcessPastStatus>) => ({ dry_run: false, ...extra }) as ProcessPastStatus;
  const inbox = (status: ProcessPastStatus) => {
    const end = sortEndOf(status, job(0, 0));
    return end && end !== "running" ? sortEndLine(end) : "";
  };

  it.each([
    { status: "done", processed: 900, total: 900, applied: 312 },
    { status: "done", processed: 0, total: 900, applied: 0 },
    { status: "done", processed: 890, total: 900, applied: 3 },
    { status: "error", error: "raw a@contoso.example", error_cause: "your mailbox sign-in failed", error_code: "sign_in" },
    { status: "error", error: "raw a@contoso.example" },
  ] as Partial<ProcessPastStatus>[])("says what the inbox says: %o", (extra) => {
    const status = applied(extra);
    const banner = pastJobEnd(status);
    expect(banner.line).toBe(inbox(status));
    expect(banner.line).not.toContain("contoso");
  });

  it("an AI that was down is no success, and a test run keeps its own words", () => {
    expect(pastJobEnd(applied({ status: "done", processed: 0, total: 900 })).ok).toBe(false);
    expect(pastJobEnd(applied({ status: "done", dry_run: true, total: 2, applied: 1 })).line).toBe(
      "Processed 2 emails — 1 would match a rule.",
    );
    expect(pastJobEnd(applied({ status: "error", dry_run: true, error: "raw a@contoso.example" })).line).toBe(
      "Processing failed: something went wrong while it ran.",
    );
  });

  it("a refused sign-in names the step of the reconnect banner, never a second run alone", () => {
    const status = applied({ status: "error", error_cause: "your mailbox sign-in failed", error_code: "sign_in" });
    expect(inbox(status)).toBe(
      "Sorting stopped: your mailbox sign-in failed. Reconnect to sign in again, then run it again in AI settings.",
    );
    const imap = sortSignInStep(reconnectAction({ provider: "imap" }, new Set()));
    expect(imap).toBe(
      "Disconnect it from the account menu, then connect it again. After that, run it again in AI settings.",
    );
    expect(pastJobEnd(status, { signInStep: imap }).line).toContain("connect it again");
  });
});

describe("email-sorting-screen: the end line and the wiring", () => {
  const banner = (end: SortEnd) =>
    renderToStaticMarkup(
      createElement(SyncBanner<EmailAccount>, {
        rows: [],
        sortEnds: [{ account: contoso("a"), end }],
        onSortHistory: () => {},
        onDismissSortEnd: () => {},
      }),
    );

  it("a done line links to the History and closes", () => {
    const html = banner({ kind: "done", sorted: 900, matched: 312, left: 0, since: "2026-12-23T10:42:00Z" });
    expect(html).toContain("Sorted 900 emails. Your rules matched 312.");
    expect(html).toContain("See what changed");
    expect(html).toContain('aria-label="Dismiss the sorting line, a@contoso.example"');
  });

  it("a stop line has no link", () => {
    const html = banner({ kind: "stopped", processed: 340, total: 900 });
    expect(html).toContain("Sorting stopped at 340 of 900.");
    expect(html).not.toContain("See what changed");
  });

  it("the gateway field reaches the mailbox, and a start reads the list at once", () => {
    const PAGE = codeOnly(read("page.tsx"));
    expect(PAGE).toContain("onPastRunStarted={() => void refreshAccounts()}");
    expect(PAGE).toContain(
      "sorting={selectedAccount.rulesJob ? sortingRow(selectedAccount) : null}",
    );
    // EM-S11b: the start of a sweep tells the watcher, then reads the list.
    expect(PAGE).toMatch(/onSweepStarted=\{\(id\) => \{\s*expectRun\(id, "sweep"\);\s*void refreshAccounts\(\);/);
    expect(codeOnly(read("components/automation/AutomationView.tsx"))).toContain("onSweepStarted={onSweepStarted}");
    expect(codeOnly(read("components/automation/BulkUnsubscribeView.tsx")).match(/onSweepStarted\?\.\(accountId\)/g)).toHaveLength(2);
    expect(codeOnly(read("lib/api.ts"))).toContain("sweepJob: mapRulesJob(raw.sweep_job),");
    // A start whose list read fails still polls: the page waits for a new list.
    expect(PAGE).toContain("const sortingPending = sweepAwaited || accounts.some((a) => a.rulesJob || a.sweepJob);");
    expect(codeOnly(read("hooks/useSortRuns.ts"))).toContain("awaiting: expectedOn === accounts");
    expect(codeOnly(read("lib/api.ts"))).toContain("rulesJob: mapRulesJob(raw.rules_job),");
    expect(codeOnly(read("components/automation/AISettingsView.tsx"))).toContain("onPastRunStarted?.();");
    // The one status read sits behind the watcher. The page starts no new poll.
    expect(PAGE).not.toContain("getProcessPastStatus");
    // The two intervals of before: the soft refresh and the account poll.
    expect(PAGE.match(/setInterval\(/g)).toHaveLength(2);
  });
});

// ── EM-S11b: the cleaner sweep in the same row ──

const sweep = (processed: number, phase: RulesJob["phase"] = "processing"): RulesJob => ({
  phase,
  processed,
  total: 0,
});
const sweeping = (n: number) => contoso("a", { sweepJob: sweep(n) });
const sorting = contoso("a", { rulesJob: job(1, 2) });
const both = contoso("a", { rulesJob: job(1, 2), sweepJob: sweep(3) });
const idle = contoso("a");

describe("email-sweep-row: a cleaner sweep in the sync banner", () => {
  const rowsOf = (account: EmailAccount, opts: { rulesStep?: string } = {}) =>
    syncBanners([account], null, { locale: "en-US", ...opts }).map((r) => [r.phase, r.line, r.detail, r.percent]);

  it("reads as a clean, with a count and no bar", () => {
    expect(rowsOf(sweeping(1200))).toEqual([["cleaning", "Cleaning up old mail", "1,200 emails labelled", null]]);
    expect(rowsOf(sweeping(1))[0][2]).toBe("1 email labelled");
    expect(rowsOf(sweeping(0))[0][2]).toBe("0 emails labelled");
  });

  it("names the download of a clean of older mail", () => {
    expect(rowsOf(contoso("a", { sweepJob: sweep(0, "downloading") }))).toEqual([
      ["cleaning", "Getting older mail to clean up", "", null],
    ]);
  });

  it("the order is the import or the Resync, then the rules run, then the sweep", () => {
    expect(rowsOf(contoso("a", { ...both, importPhase: "resyncing" }))[0][0]).toBe("resyncing");
    expect(rowsOf(contoso("a", { sweepJob: sweep(5), importPhase: "resyncing" }))[0][0]).toBe("resyncing");
    expect(rowsOf(both).map((r) => r[0])).toEqual(["sorting"]);
  });

  it("stays in the header while the rules step shows, because the step draws no sweep", () => {
    expect(rowsOf(sweeping(5), { rulesStep: "a" }).map((r) => r[0])).toEqual(["cleaning"]);
    expect(rowsOf(sorting, { rulesStep: "a" })).toHaveLength(0);
    expect(rowsOf(both, { rulesStep: "a" }).map((r) => r[0])).toEqual(["cleaning"]);
  });
});

describe("email-sweep-end: how a sweep ended", () => {
  const line = (status: Parameters<typeof sortEndOf>[0], last = sweep(120)) => {
    const end = sortEndOf(status, last, "sweep");
    return end && end !== "running" ? sortEndLine(end, { locale: "en-US" }) : end;
  };

  it("counts labelled mail only", () => {
    expect(line({ status: "done", categorized: 312, failed: 0, no_evidence: 0 })).toBe(
      "Cleaning finished. Labelled 312 emails.",
    );
    expect(line({ status: "done", categorized: 2, no_evidence: 1 })).toBe(
      "Cleaning finished. Labelled 2 emails. 1 email had no match, so it has no label.",
    );
    expect(line({ status: "done", categorized: 2, failed: 3 })).toBe(
      "Cleaning finished. Labelled 2 emails. 3 emails could not be labelled. Run it again in the Email Cleaner.",
    );
    expect(line({ status: "done", categorized: 0, no_evidence: 9 })).toBe(
      "Cleaning finished. It found no label to add.",
    );
  });

  it("a failed sweep names its cause and a step in the Email Cleaner", () => {
    expect(line({ status: "error", error: "x@contoso.example", error_cause: "your mailbox sign-in failed", error_code: "sign_in" })).toBe(
      `Cleaning stopped: your mailbox sign-in failed. ${SWEEP_RECONNECT}`,
    );
    expect(line({ status: "error", error: "x@contoso.example" })).toBe(
      "Cleaning stopped: something went wrong while it ran. Run it again in the Email Cleaner.",
    );
    expect(sortSignInStep({ kind: "unavailable", text: "Ask your admin." }, "sweep")).toBe(
      "Ask your admin. After that, run it again in the Email Cleaner.",
    );
  });

  it.each([{ status: "idle" as const }, {}, null])("a sweep that is gone (%o) never reads as done", (status) => {
    expect(line(status)).toBe(
      "Cleaning stopped. It labelled at least 120 emails. Run it again in the Email Cleaner. " +
        "It skips the mail that it already labelled.",
    );
    expect(line(status, sweep(0, "downloading"))).not.toContain("at least");
    expect(endRun(sortEndOf(status, sweep(1), "sweep") as SortEnd)).toBe("sweep");
  });

  it("a failed sweep says how much it labelled before it stopped", () => {
    expect(line({ status: "error", categorized: 3 })).toBe(
      "Cleaning stopped: something went wrong while it ran. It labelled 3 emails before that. " +
        "Run it again in the Email Cleaner.",
    );
    expect(line({ status: "error", applied: 1 })).toContain("It labelled 1 email before that.");
    expect(line({ status: "error", categorized: 0 })).not.toContain("before that");
  });

  it("a sweep of mail that is gone claims nothing about labels", () => {
    expect(line({ status: "done", categorized: 0, gone: 2 })).toBe(
      "Cleaning finished. 2 emails were no longer in your mailbox.",
    );
    expect(line({ status: "done", categorized: 0, gone: 1 })).toContain("1 email was no longer");
    expect(line({ status: "done", categorized: 0, gone: 1, no_evidence: 4 })).toBe(
      "Cleaning finished. It found no label to add.",
    );
  });

  const html = (end: SortEnd) =>
    renderToStaticMarkup(
      createElement(SyncBanner<EmailAccount>, {
        rows: [],
        sortEnds: [{ account: contoso("a"), end }],
        onSortHistory: () => {},
        onDismissSortEnd: () => {},
      }),
    );
  const since = "2026-12-23T10:42:00+00:00";

  it("the link shows only when the run wrote rows and its start is known", () => {
    const endOf = (status: object) => sortEndOf(status, sweep(3), "sweep") as SortEnd;
    for (const status of ["done", "error"]) {
      expect(html(endOf({ status, categorized: 3, started_at: since }))).toContain("See what changed");
      expect(html(endOf({ status, categorized: 0, started_at: since }))).not.toContain("See what changed");
      expect(html(endOf({ status, categorized: 3 }))).not.toContain("See what changed");
    }
    expect(html({ kind: "stopped", processed: 3, total: 0, sweep: true })).not.toContain("See what changed");
    expect(html({ kind: "done", sorted: 3, matched: 1, left: 0 })).not.toContain("See what changed");
    expect(
      sortEndOf({ status: "done", processed: 1, total: 1, started_at: since }, job(1, 1)),
    ).toMatchObject({ since });
  });

  it("each close button names its kind", () => {
    expect(html({ kind: "nothing" })).toContain('aria-label="Dismiss the sorting line, a@contoso.example"');
    expect(html({ kind: "swept", labelled: 1, noMatch: 0, failed: 0 })).toContain(
      'aria-label="Dismiss the cleaning line, a@contoso.example"',
    );
  });

  it("the inbox and the Email Cleaner share the words and the tone", () => {
    const partial: SortEnd = { kind: "swept", labelled: 2, noMatch: 0, failed: 1 };
    expect(sortEndTone(partial)).toBe("warning");
    expect(html(partial)).toContain("text-warning");
    const view = codeOnly(read("components/automation/BulkUnsubscribeView.tsx"));
    expect(view).toContain("sortEndLine(end, { signInStep })");
    expect(view).toContain("const tone = sortEndTone(end);");
    // `load` clears the error banner, so the end of a sweep draws after it.
    expect(view.match(/load\(\);\s*showEnd\?\.\(\);/g)).toHaveLength(2);
    const page = codeOnly(read("page.tsx"));
    expect(page).toContain('sweepSignInStep={selectedAccount ? signInStepOf(selectedAccount, "sweep") : undefined}');
    expect(page).toContain("signInStepFor={(a, end) => signInStepOf(a, endRun(end))}");
    expect(codeOnly(read("components/automation/AutomationView.tsx"))).toContain("signInStep={sweepSignInStep}");
  });
});

describe("email-sweep-watch: a rules run and a sweep on one mailbox", () => {
  const settled = () => new Promise((done) => setTimeout(done, 0));
  function watch(answers: { rules?: object; sweep?: object[] } = {}) {
    let ends: ReadonlyMap<string, SortEnd> = new Map();
    const sweeps = [...(answers.sweep ?? [])];
    const status = vi.fn(async (_id: string, run: string) =>
      run === "sweep"
        ? (sweeps.shift() ?? { status: "idle" })
        : (answers.rules ?? { status: "done", processed: 2, total: 2, applied: 1 }),
    );
    const reread = vi.fn();
    const watcher = sortRunWatcher({ status, reread, emit: (e) => (ends = e) });
    const asked = () => status.mock.calls.map(([, run]) => run);
    return { watcher, reread, asked, ends: () => [...ends.keys()].sort(), end: (k: string) => ends.get(k) };
  }

  it("a rules run that ends beside a sweep draws one end, and the sweep is no stop", async () => {
    const w = watch({ sweep: [{ status: "done", categorized: 4 }] });
    w.watcher.observe([sweeping(1)]);
    w.watcher.observe([both]);
    await settled();
    expect(w.asked()).toEqual([]);
    expect(w.ends()).toEqual([]);
    w.watcher.observe([sweeping(3)]);
    await settled();
    expect(w.asked()).toEqual(["rules"]);
    expect(w.ends()).toEqual(["a:rules"]);
    w.watcher.observe([idle]);
    await settled();
    expect(w.asked()).toEqual(["rules", "sweep"]);
    expect(w.ends()).toEqual(["a:rules", "a:sweep"]);
    w.watcher.dismiss("a", "rules");
    expect(w.ends()).toEqual(["a:sweep"]);
    w.watcher.observe([contoso("a")]);
    await settled();
    expect(w.asked()).toEqual(["rules", "sweep"]);
  });

  it("a sweep that ends while a rules run goes on shows its end at once", async () => {
    const w = watch({ sweep: [{ status: "done", categorized: 4 }] });
    w.watcher.observe([both]);
    w.watcher.observe([sorting]);
    await settled();
    expect(w.asked()).toEqual(["sweep"]);
    expect(w.ends()).toEqual(["a:sweep"]);
  });

  it("a sweep that ends before the first read of the list still shows its end", async () => {
    const w = watch({ sweep: [{ status: "done", categorized: 4 }] });
    w.watcher.expect("a", "sweep");
    w.watcher.observe([idle]);
    await settled();
    expect(w.end("a:sweep")?.kind).toBe("swept");
  });

  it("a second sweep removes the line of the first", async () => {
    const w = watch({ sweep: [{ status: "done", categorized: 4 }] });
    w.watcher.observe([sweeping(1)]);
    w.watcher.observe([idle]);
    await settled();
    expect(w.ends()).toEqual(["a:sweep"]);
    w.watcher.expect("a", "sweep");
    expect(w.ends()).toEqual([]);
  });

  it("a mailbox that leaves the list takes both runs with it", async () => {
    const w = watch();
    w.watcher.observe([both]);
    w.watcher.observe([]);
    await settled();
    expect(w.asked()).toEqual([]);
    expect(w.ends()).toEqual([]);
  });
});

describe("email-sweep-history: the line of a filtered History", () => {
  const now = new Date(2026, 11, 23, 15, 0);
  it("names the time, the day of another day, and a full page", () => {
    const at = new Date(2026, 11, 23, 10, 42).toISOString();
    expect(historySinceLine(at, false, now, "en-GB")).toBe("Showing the changes since 10:42.");
    expect(historySinceLine(at, true, now, "en-GB")).toBe("Showing the newest 200 changes since 10:42.");
    expect(historySinceLine(new Date(2026, 11, 22, 10, 42).toISOString(), false, now, "en-GB")).toBe(
      "Showing the changes since 22 Dec, 10:42.",
    );
  });
});
