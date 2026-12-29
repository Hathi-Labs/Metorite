// WS-17 EM-T6d part 2: the rules step, the drafting step and "Done".
//
// Spec: `project-docs/specs/email_app_master_plan.md` §10.4.7, "EM-T6d",
// items 8 to 11, plus two follow-ups of the EM-T6b review (a paused mailbox,
// and a count over the estimate) and the owner decision (d) of #576: the
// automatic rule run touches only new mail, so the step offers "Process past
// emails" for the imported mail.
//
// vitest here runs in the node environment and reads `*.test.ts` only. The
// decisions run from `onboarding.ts` with a fake `RulesStepApi`, the view is
// drawn with `createElement`, and the container's and the page's wiring is
// held by source scans with the comments stripped.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isKnownIcon } from "@/lib/icons";

import { OnboardingPanel } from "../components/OnboardingPanel";
import { RulesStepView, type RulesStepViewProps } from "../components/OnboardingRulesStep";
import { Toggle } from "../components/automation/ui";
import { isFirstSyncPending, shouldPollFirstSync } from "./connect";
import { useEmailStore } from "./emailStore";
import {
  REPLY_RULE_NAMES,
  REPLY_SYSTEM_TYPES,
  RULES_STEP_COPY,
  hasEnabledReplyRule,
  importPanelShows,
  importProgress,
  installRecommendedRules,
  installedLine,
  isReplyRule,
  onboardingStage,
  processPastFrom,
  readAutoRunSwitch,
  readDraftSwitch,
  saveAutoRunDefault,
  PROCESS_PAST_MAX_SPAN_DAYS,
  SORT_POLL_MS,
  readSortEstimate,
  readSortState,
  rulesStepPhase,
  setAutoRun,
  setDraftReplies,
  settingsSaver,
  sortEstimateView,
  sortPollDelay,
  sortSpanDays,
  syncBanners,
  type RulesStepApi,
  type SortEstimate,
} from "./onboarding";
import type { AssistantSettings, AssistantSettingsSave, EmailAccount } from "./types";

const EMAIL_APP = join(__dirname, "..");

function read(rel: string): string {
  return readFileSync(join(EMAIL_APP, rel), { encoding: "utf-8" });
}

/** Source with `//` and block comments removed, so prose cannot pass a scan. */
function codeOnly(src: string): string {
  return src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

const DAY = 86_400_000;
const NOW = new Date(2026, 9, 3, 12, 0, 0);
const daysAgo = (n: number) => new Date(NOW.getTime() - n * DAY).toISOString();

/** A mailbox whose import of 3 months ended. */
const IMPORTED = {
  importSince: daysAgo(90),
  onboardingDone: false,
  syncStatus: "idle",
  syncEnabled: true,
  initialSyncDone: true,
};

// ── The stage and the two review follow-ups ────────────────────────────────

describe("the stage after the import (item 8)", () => {
  it("is rules once the import ended, and null after Done", () => {
    expect(onboardingStage(IMPORTED)).toBe("rules");
    expect(onboardingStage({ ...IMPORTED, onboardingDone: true })).toBeNull();
    expect(onboardingStage({ ...IMPORTED, syncStatus: "error" })).toBeNull();
    expect(onboardingStage({ ...IMPORTED, importSince: null })).toBeNull();
  });
});

describe("a mailbox with sync off shows no frozen panel (EM-T6b review)", () => {
  const running = { ...IMPORTED, initialSyncDone: false, importPhase: "importing" };

  it("onboardingStage is null for sync off, in both stages", () => {
    expect(onboardingStage({ ...running, syncEnabled: false })).toBeNull();
    expect(onboardingStage({ ...IMPORTED, syncEnabled: false })).toBeNull();
    // Absent is not off.
    expect(onboardingStage({ ...running, syncEnabled: undefined })).toBe("importing");
  });

  it("isFirstSyncPending is false, so the page polls nothing and draws no banner", () => {
    expect(isFirstSyncPending({ ...running, syncEnabled: false })).toBe(false);
    expect(shouldPollFirstSync([{ ...running, syncEnabled: false }])).toBe(false);
    expect(isFirstSyncPending(running)).toBe(true);
  });

  it("importPanelShows never draws the progress panel for sync off", () => {
    expect(importPanelShows({ ...running, syncEnabled: false })).toBe(false);
    expect(importPanelShows(running)).toBe(true);
  });

  it("the sync banner draws no row for sync off (EM-S9)", () => {
    const page = codeOnly(read("page.tsx"));
    expect(page).toContain(
      "const syncRows = syncBanners(accounts, importPanelAccount?.id ?? null, { rulesStep: rulesStepFor });",
    );
    expect(syncBanners([{ ...running, id: "a", syncEnabled: false }], null)).toEqual([]);
    expect(syncBanners([{ ...running, id: "a" }], null).map((r) => r.account.id)).toEqual(["a"]);
  });
});

describe("the bar stops at 100% when the count passes the estimate (EM-T6b review)", () => {
  it("clamps the percent and draws aria-valuenow 100", () => {
    const over = { ...IMPORTED, initialSyncDone: false, importPhase: "importing", importCount: 3400, importEstimate: 3100 };
    const view = importProgress(over, { now: NOW, locale: "en-US" });
    expect(view.percent).toBe(100);
    const out = renderToStaticMarkup(createElement(OnboardingPanel, { address: "ravi@contoso.test", progress: view }));
    expect(out).toContain('aria-valuenow="100"');
    expect(out).toContain("3,400 of about 3,100 messages");
    expect(out).not.toContain('aria-valuenow="110"');
  });
});

// ── The decisions of the rules step ─────────────────────────────────────────

describe("the phase of the rules step", () => {
  it("is checking while the read runs, choose with no enabled rule, ready with one", () => {
    expect(rulesStepPhase(null)).toBe("checking");
    expect(rulesStepPhase([])).toBe("choose");
    expect(rulesStepPhase([{ enabled: false }])).toBe("choose");
    expect(rulesStepPhase([{ enabled: false }, { enabled: true }])).toBe("ready");
  });

  it("counts what the install added", () => {
    expect(installedLine(0)).toBeNull();
    expect(installedLine(1)).toBe("Metorite added 1 rule.");
    expect(installedLine(10)).toBe("Metorite added 10 rules.");
  });
});

describe("Process past emails over the imported mail (owner decision (d))", () => {
  it("starts on the date of import_since", () => {
    expect(processPastFrom({ importSince: "2026-07-05T12:00:00Z" }, NOW)).toBe("2026-07-05");
  });

  it("offers nothing for 'Only new mail', or with no range", () => {
    expect(processPastFrom({ importSince: new Date(NOW.getTime() - 60_000).toISOString() }, NOW)).toBeNull();
    expect(processPastFrom({ importSince: null }, NOW)).toBeNull();
    expect(processPastFrom({ importSince: "x" }, NOW)).toBeNull();
  });

  it("the copy says the automatic run sorts new mail, and the imported mail needs one run", () => {
    expect(RULES_STEP_COPY.readyBody).toMatch(/each new message/);
    expect(RULES_STEP_COPY.readyBody).toMatch(/mail you imported/);
    expect(RULES_STEP_COPY.processPast).toBe("Sort my imported mail");
  });
});

/** A fake API that records each call. */
function fakeApi(settings: AssistantSettings) {
  const calls: Array<[string, unknown]> = [];
  const api: RulesStepApi = {
    listRules: async (id) => {
      calls.push(["listRules", id]);
      return [];
    },
    installPresetRules: async (id) => {
      calls.push(["installPresetRules", id]);
      return { installed: ["Needs Reply", "Newsletter"] };
    },
    getAssistantSettings: async (id) => {
      calls.push(["getAssistantSettings", id]);
      return { ...settings };
    },
    saveAssistantSettings: async (s) => {
      calls.push(["saveAssistantSettings", s]);
      return s;
    },
    finishOnboarding: async (id) => {
      calls.push(["finishOnboarding", id]);
      return { id, onboardingDone: true } as EmailAccount;
    },
    // EM-T8f-2: the copy of rules. `mailboxSettings.test.ts` fences it.
    copyRules: async (from, to) => {
      calls.push(["copyRules", [from, to]]);
      return { copied: [], renamed: [], leftOut: [] };
    },
    // EM-S10: the count before the sort.
    estimateSort: async (id, from) => {
      calls.push(["estimateSort", [id, from]]);
      return { ...ESTIMATE };
    },
    // EM-S10 fix round 1: the run status, read before the estimate.
    sortStatus: async (id) => {
      calls.push(["sortStatus", id]);
      return { status: "idle" as const };
    },
  };
  return { api, calls };
}

/** An estimate of 340 messages, all of them in one run (EM-S10). */
const ESTIMATE = {
  in_range: 400,
  eligible: 340,
  already_processed: 60,
  held_back: 0,
  will_process: 340,
  capped: false,
  limit: 1000,
  max_span_days: 366,
};

const SETTINGS = {
  account_id: "acc-1",
  about: "Founder of a small design studio",
  signature: "Ravi",
  auto_run: true,
  cold_email_blocker: "OFF",
  digest_frequency: "WEEKLY",
  personal_instructions: "Keep it short.",
  writing_style: "Plain",
  draft_replies: false,
} as unknown as AssistantSettings;

describe("the rules actions (item 9)", () => {
  it("Use the recommended rules calls installPresetRules once, with the account id", async () => {
    const { api, calls } = fakeApi(SETTINGS);
    expect(await installRecommendedRules(api, "acc-1")).toEqual(["Needs Reply", "Newsletter"]);
    expect(calls).toEqual([["installPresetRules", "acc-1"]]);
  });
});

describe("the drafting switch (item 10, D-EM-6)", () => {
  it("turning it on saves draft_replies: true and changes no other field", async () => {
    const { api, calls } = fakeApi(SETTINGS);
    await setDraftReplies(api, "acc-1", true);
    expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings", "saveAssistantSettings"]);
    const saved = calls[1][1] as Record<string, unknown>;
    expect(saved).toEqual({ ...SETTINGS, draft_replies: true, changed: ["draft_replies"] });
    // Task 2305: a save of the drafting switch records no Auto-run choice.
    expect("auto_run_choice" in saved).toBe(false);
    for (const k of Object.keys(SETTINGS)) {
      if (k !== "draft_replies") expect(saved[k], k).toEqual((SETTINGS as unknown as Record<string, unknown>)[k]);
    }
  });

  it("turning it off again saves draft_replies: false", async () => {
    const { api, calls } = fakeApi({ ...SETTINGS, draft_replies: true });
    await setDraftReplies(api, "acc-1", false);
    expect((calls[1][1] as AssistantSettings).draft_replies).toBe(false);
  });

  it("seeds the switch from the stored setting: true reads ON, false reads OFF (fix round 1, P1)", async () => {
    for (const stored of [true, false]) {
      const { api, calls } = fakeApi({ ...SETTINGS, draft_replies: stored });
      expect(await readDraftSwitch(api, "acc-1")).toEqual({ state: "ready", on: stored });
      // A read only: nothing is saved by showing the switch.
      expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings"]);
    }
  });

  it("a new mailbox reads OFF (D-EM-6): no field, or not exactly true", async () => {
    const { draft_replies: _omit, ...noField } = SETTINGS as unknown as Record<string, unknown>;
    void _omit;
    const { api } = fakeApi(noField as unknown as AssistantSettings);
    expect(await readDraftSwitch(api, "acc-1")).toEqual({ state: "ready", on: false });
  });

  it("a failed read is 'failed', never a guess", async () => {
    const { api } = fakeApi(SETTINGS);
    api.getAssistantSettings = async () => {
      throw new Error("503");
    };
    expect(await readDraftSwitch(api, "acc-1")).toEqual({ state: "failed" });
  });

  it("the step reads the setting on every mount once ready, and writes only when the switch moves", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain('const [draft, setDraft] = useState<DraftSwitch>({ state: "loading" });');
    expect(src).toMatch(
      /useEffect\(\(\) => \{\s*if \(phase !== "ready"\) return;[\s\S]*?readDraftSwitch\(RULES_API, account\.id\)\.then\(\(d\) => live && setDraft\(d\)\);[\s\S]*?\}, \[phase, account\.id\]\);/,
    );
    // The only write path is the switch's own handler.
    expect(src.match(/setDraftReplies\(/g)).toHaveLength(1);
    expect(src).toMatch(/const changeDraft = async \(on: boolean\) => \{[\s\S]*?await setDraftReplies\(RULES_API, account\.id, on\);/);
    expect(src).toContain("onDraftChange={(on) => void changeDraft(on)}");
    expect(src).not.toMatch(/useState\(false\);\s*\/\/|draftOn, setDraftOn/);
  });
});

describe("the Auto-run switch (WS-17 EM-G11c2, G2)", () => {
  it("turning it on saves auto_run: true and changes no other field", async () => {
    const { api, calls } = fakeApi({ ...SETTINGS, auto_run: false });
    await setAutoRun(api, "acc-1", true);
    expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings", "saveAssistantSettings"]);
    // Task 2305: the member's own act carries the marker of the choice.
    expect(calls[1][1]).toEqual({ ...SETTINGS, auto_run: true, auto_run_choice: true, changed: ["auto_run"] });
  });

  it("a move to OFF is a choice too, and sends the marker (task 2305)", async () => {
    const { api, calls } = fakeApi({ ...SETTINGS, auto_run: true });
    await setAutoRun(api, "acc-1", false);
    expect(calls[1][1]).toEqual({ ...SETTINGS, auto_run: false, auto_run_choice: true, changed: ["auto_run"] });
  });

  it("draws the stored value, and only a stored true reads ON", async () => {
    for (const stored of [true, false]) {
      const { api, calls } = fakeApi({ ...SETTINGS, auto_run: stored });
      expect(await readAutoRunSwitch(api, "acc-1")).toEqual({ state: "ready", on: stored });
      expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings"]);
    }
    const { api } = fakeApi({ ...SETTINGS, auto_run: undefined } as unknown as AssistantSettings);
    expect(await readAutoRunSwitch(api, "acc-1")).toEqual({ state: "ready", on: false });
  });

  it("a failed read is 'failed', never a guess", async () => {
    const { api } = fakeApi(SETTINGS);
    api.getAssistantSettings = async () => {
      throw new Error("503");
    };
    expect(await readAutoRunSwitch(api, "acc-1")).toEqual({ state: "failed" });
  });

  it("the step reads it once ready, and writes it only when the switch moves", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toMatch(
      /readAutoRunSwitch\(RULES_API, account\.id\)\.then\(\(a\) => live && setAutoRunState\(a\)\);[\s\S]*?\}, \[phase, account\.id\]\);/,
    );
    expect(src.match(/setAutoRun\(/g)).toHaveLength(1);
    expect(src).toMatch(/const changeAutoRun = async \(on: boolean\) => \{[\s\S]*?await setAutoRun\(RULES_API, account\.id, on\);/);
    expect(src).toContain("onAutoRunChange={(on) => void changeAutoRun(on)}");
  });
});

describe("the Auto-run switch starts ON with no stored choice (task 2267)", () => {
  const NO_CHOICE = { ...SETTINGS, auto_run: false, auto_run_chosen: false } as AssistantSettings;

  it("no stored choice: the switch starts ON, and loading saves nothing", async () => {
    const { api, calls } = fakeApi(NO_CHOICE);
    expect(await readAutoRunSwitch(api, "acc-1")).toEqual({ state: "ready", on: true, unsaved: true });
    expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings"]);
  });

  it("Done saves auto_run: true through the existing save", async () => {
    const { api, calls } = fakeApi(NO_CHOICE);
    const sw = await readAutoRunSwitch(api, "acc-1");
    expect(await saveAutoRunDefault(api, "acc-1", sw)).toBe(true);
    expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings", "getAssistantSettings", "saveAssistantSettings"]);
    expect((calls[2][1] as AssistantSettings).auto_run).toBe(true);
    // Task 2305: Done is the member's act, so the server stamps the choice.
    expect((calls[2][1] as AssistantSettingsSave).auto_run_choice).toBe(true);
  });

  it("OFF before Done: the move saves false, and Done then saves nothing new", async () => {
    const { api, calls } = fakeApi(NO_CHOICE);
    await setAutoRun(api, "acc-1", false);
    expect((calls[1][1] as AssistantSettings).auto_run).toBe(false);
    // The step now holds { ready, on: false } with no `unsaved` mark.
    const before = calls.length;
    expect(await saveAutoRunDefault(api, "acc-1", { state: "ready", on: false })).toBe(false);
    expect(calls).toHaveLength(before);
  });

  it("a stored false shows OFF, and Done saves nothing new", async () => {
    const { api, calls } = fakeApi({ ...SETTINGS, auto_run: false, auto_run_chosen: true } as AssistantSettings);
    const sw = await readAutoRunSwitch(api, "acc-1");
    expect(sw).toEqual({ state: "ready", on: false });
    expect(await saveAutoRunDefault(api, "acc-1", sw)).toBe(false);
    expect(calls.map((c) => c[0])).toEqual(["getAssistantSettings"]);
  });

  it("a stored true shows ON and Done saves nothing", async () => {
    const { api, calls } = fakeApi({ ...SETTINGS, auto_run: true, auto_run_chosen: true } as AssistantSettings);
    const sw = await readAutoRunSwitch(api, "acc-1");
    expect(sw).toEqual({ state: "ready", on: true });
    expect(await saveAutoRunDefault(api, "acc-1", sw)).toBe(false);
    expect(calls).toHaveLength(1);
  });

  it("only Done saves the default: Skip does not, and a failed save keeps the step open", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src.match(/saveAutoRunDefault\(/g)).toHaveLength(1);
    expect(src).toContain("onSkip={() => void finish()}");
    expect(src).toMatch(/if \(saveDefault\) \{[\s\S]*?await saveAutoRunDefault\(RULES_API, account\.id, autoRun\);[\s\S]*?\}\s*const updated/);
  });

  it("the ON title and body read right for the default", () => {
    const out = view({ phase: "ready", autoRun: { state: "ready", on: true, unsaved: true } });
    expect(out).toContain(">Your AI rules are on<");
    expect(out).toMatch(/role="switch"[^>]*aria-checked="true"[\s\S]*Run my rules on new mail/);
    expect(RULES_STEP_COPY.autoRunOffBody).toMatch(/sort no new mail/);
  });
});

describe("Done (item 11)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("updateEmailAccount sends PATCH /email/accounts/{id} with onboarding_done: true", async () => {
    const calls: Array<{ url: string; method?: string; body?: unknown }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url: String(url), method: init?.method, body: JSON.parse(String(init?.body)) });
        return new Response(JSON.stringify({ id: "acc-1", onboarding_done: true }), { status: 200 });
      }),
    );
    const api = await import("./api");
    const account = await api.updateEmailAccount("acc-1", { onboardingDone: true });
    expect(calls).toEqual([{ url: "/api/email/accounts/acc-1", method: "PATCH", body: { onboarding_done: true } }]);
    expect(account.onboardingDone).toBe(true);
  });

  it("Done, Skip for now and Skip setup all send it, and the step then draws nothing", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("finishOnboarding: (accountId) => updateEmailAccount(accountId, { onboardingDone: true }),");
    expect(src).toContain("onSkip={() => void finish()}");
    expect(src).toContain("onDone={() => void finish(true)}");
    expect(src).toMatch(
      /const updated = await RULES_API\.finishOnboarding\(account\.id\);\s*setFinished\(true\);\s*onFinished\(updated\);/,
    );
    expect(src).toContain("if (finished) return null;");
  });
});

// ── The view ───────────────────────────────────────────────────────────────

const noop = () => {};

function view(over: Partial<RulesStepViewProps>): string {
  const props: RulesStepViewProps = {
    phase: "choose",
    installed: 0,
    installedNone: false,
    busy: null,
    error: null,
    replyRule: true,
    draft: { state: "ready", on: false },
    settingsBusy: false,
    pastFrom: "2026-07-05",
    sort: { state: "ready", estimate: ESTIMATE },
    onRecommended: noop,
    onChooseOwn: noop,
    onSkip: noop,
    onProcessPast: noop,
    onDraftChange: noop,
    onInsights: noop,
    onDone: noop,
    ...over,
  };
  return renderToStaticMarkup(createElement(RulesStepView, props));
}

/** The visible text of each `<button>`, and its attributes. */
function buttons(markup: string): Array<{ text: string; attrs: string }> {
  return [...markup.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)].map((m) => ({
    attrs: m[1],
    text: m[2].replace(/<[^>]*>/g, "").trim(),
  }));
}

describe("one save at a time for both switches (EM-G11c2 fix round 1)", () => {
  it("refuses a second save while the first runs, then takes the next", async () => {
    const saver = settingsSaver();
    let release: () => void = () => {};
    const calls: string[] = [];
    const first = saver.run(
      () => new Promise<void>((done) => {
        calls.push("first");
        release = done;
      }),
    );
    expect(saver.busy()).toBe(true);
    expect(await saver.run(async () => void calls.push("second"))).toBe(false);
    release();
    expect(await first).toBe(true);
    expect(saver.busy()).toBe(false);
    expect(await saver.run(async () => void calls.push("third"))).toBe(true);
    expect(calls).toEqual(["first", "third"]);
  });

  it("a failed save frees the guard and passes the failure up", async () => {
    const saver = settingsSaver();
    await expect(saver.run(async () => {
      throw new Error("503");
    })).rejects.toThrow("503");
    expect(saver.busy()).toBe(false);
  });

  it("one busy flag disables both switches", () => {
    const out = view({ phase: "ready", settingsBusy: true, autoRun: { state: "ready", on: false } });
    const sw = buttons(out).filter((b) => b.attrs.includes('role="switch"'));
    expect(sw).toHaveLength(2);
    for (const s of sw) expect(s.attrs).toMatch(/disabled=""/);
    const idle = view({ phase: "ready", settingsBusy: false, autoRun: { state: "ready", on: false } });
    for (const s of buttons(idle).filter((b) => b.attrs.includes('role="switch"'))) {
      expect(s.attrs).not.toMatch(/disabled=""/);
    }
  });

  it("both handlers save through the one guard", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("const [saver] = useState(() => settingsSaver());");
    expect(src.match(/await saveSetting\(/g)).toHaveLength(2);
    expect(src).not.toMatch(/draftBusy|autoRunBusy/);
  });
});

describe("the Auto-run switch draws (G2)", () => {
  it("OFF: the title says the rules are ready, not on", () => {
    const out = view({ phase: "ready", autoRun: { state: "ready", on: false } });
    expect(out).toContain(">Your AI rules are ready<");
    expect(out).not.toContain(">Your AI rules are on<");
    expect(out).toContain(RULES_STEP_COPY.autoRunOffBody.replace(/"/g, "&quot;"));
  });

  it("ON: the title says the rules are on", () => {
    const out = view({ phase: "ready", autoRun: { state: "ready", on: true } });
    expect(out).toContain(">Your AI rules are on<");
    expect(out).not.toContain(">Your AI rules are ready<");
  });

  it("while the value loads, or after a failed read, the title claims no ON", () => {
    for (const autoRun of [{ state: "loading" }, { state: "failed" }] as const) {
      expect(view({ phase: "ready", autoRun })).toContain(">Your AI rules are ready<");
    }
  });

  it("OFF: the switch reads OFF, and the body says the rules sort no new mail", () => {
    const out = view({ phase: "ready", autoRun: { state: "ready", on: false } });
    expect(out).toMatch(/<label[^>]*>[\s\S]*role="switch"[^>]*aria-checked="false"[\s\S]*Run my rules on new mail<\/label>/);
    expect(out).toContain(RULES_STEP_COPY.autoRunOffBody.replace(/"/g, "&quot;"));
    expect(out).not.toContain(RULES_STEP_COPY.readyBody);
  });

  it("ON: the switch reads ON, and the body of main stands", () => {
    const out = view({ phase: "ready", autoRun: { state: "ready", on: true } });
    expect(out).toMatch(/role="switch"[^>]*aria-checked="true"[\s\S]*Run my rules on new mail/);
    expect(out).toContain(RULES_STEP_COPY.readyBody);
  });

  it("a failed read keeps the switch disabled and says so", () => {
    const out = view({ phase: "ready", autoRun: { state: "failed" } });
    expect(out).toContain(RULES_STEP_COPY.autoRunReadFailed);
  });
});

describe("the rules step draws (items 8 to 11)", () => {
  it("choose: the title, the sort line and the three actions", () => {
    const out = view({ phase: "choose" });
    expect(out).toContain(">Set up AI rules<");
    expect(out).toContain(RULES_STEP_COPY.body);
    expect(RULES_STEP_COPY.body).toMatch(/sort/i);
    expect(RULES_STEP_COPY.body).toMatch(/mail you imported/);
    const texts = buttons(out).map((b) => b.text);
    expect(texts).toEqual(
      expect.arrayContaining(["Use the recommended rules", "Choose my own", "Skip for now"]),
    );
    expect(out).toContain('aria-label="Skip setup"');
    // The drafting switch waits for a rule (item 10).
    expect(out).not.toContain('role="switch"');
  });

  it("ready: sort the imported mail, the switch OFF, See insights and Done", () => {
    const out = view({ phase: "ready", installed: 10 });
    expect(out).toContain(">Your AI rules are on<");
    expect(out).toContain("Metorite added 10 rules.");
    expect(out).toContain(RULES_STEP_COPY.readyBody);
    const texts = buttons(out).map((b) => b.text);
    expect(texts).toEqual(expect.arrayContaining(["Sort my imported mail", "See insights", "Done"]));
    const sw = buttons(out).filter((b) => b.attrs.includes('role="switch"'));
    expect(sw).toHaveLength(1);
    expect(sw[0].attrs).toContain('aria-checked="false"');
    expect(out).toMatch(/<label[^>]*>[\s\S]*role="switch"[\s\S]*Draft replies for me<\/label>/);
  });

  it("ready with no imported mail: no sort action, and a plain line", () => {
    const out = view({ phase: "ready", pastFrom: null });
    expect(buttons(out).map((b) => b.text)).not.toContain("Sort my imported mail");
    expect(out).toContain(RULES_STEP_COPY.readyBodyNoImport);
  });

  it("checking: no action row yet, only the way out", () => {
    const out = view({ phase: "checking" });
    expect(out).toContain('aria-busy="true"');
    expect(buttons(out).map((b) => b.text)).toEqual([""]);
    expect(out).toContain('aria-label="Skip setup"');
  });

  it("names no model, in any phase or state", () => {
    for (const phase of ["checking", "choose", "ready"] as const) {
      for (const pastFrom of ["2026-07-05", null]) {
        const out = view({ phase, pastFrom, installed: 3, error: RULES_STEP_COPY.failed, draft: { state: "ready", on: true } });
        expect(out, phase).not.toMatch(/model/i);
      }
    }
    for (const text of Object.values(RULES_STEP_COPY)) expect(text).not.toMatch(/model/i);
  });

  it("the switch's OFF track is visible in light mode (visual review)", () => {
    // `bg-secondary` is about 96% light in light mode, the same as the white
    // card under it, so the OFF switch vanished. The track is now a token
    // that reads in both modes.
    const off = renderToStaticMarkup(createElement(Toggle, { enabled: false, onChange: noop }));
    const on = renderToStaticMarkup(createElement(Toggle, { enabled: true, onChange: noop }));
    expect(off).toContain("bg-muted-foreground/30");
    expect(off).not.toMatch(/\bbg-secondary\b/);
    expect(on).toMatch(/\bbg-primary\b/);
  });

  it("an error draws as an alert", () => {
    expect(view({ error: RULES_STEP_COPY.failed })).toMatch(/role="alert"[^>]*>Metorite could not save that\. Try again\.</);
  });

  it("names only icons that exist, so none falls back to Zap", () => {
    const src = read("components/OnboardingRulesStep.tsx");
    const names = [...src.matchAll(/(?:name|icon)=(?:"|\{ready \? ")([A-Za-z0-9]+)"/g)].map((m) => m[1]);
    names.push("CheckCircle2", "Sparkles", "History", "X");
    for (const n of names) expect(isKnownIcon(n), n).toBe(true);
  });
});

describe("the handlers of the view", () => {
  /** The source of each `<Button …>` element in RulesStepView, comments stripped. */
  function blocks(): string[] {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    const body = src.slice(src.indexOf("export function RulesStepView("), src.indexOf("export function OnboardingRulesStep("));
    return body.split("<Button").slice(1).map((b) => b.slice(0, b.search(/<\/Button>|\/>/)));
  }
  const find = (label: string) => blocks().filter((b) => b.includes(label));

  it("each action calls its own handler", () => {
    expect(find("COPY.recommended")[0]).toContain("onClick={p.onRecommended}");
    expect(find("COPY.chooseOwn")[0]).toContain("onClick={p.onChooseOwn}");
    expect(find("COPY.skipForNow")[0]).toContain("onClick={p.onSkip}");
    // EM-S10: the sort action's text comes from the estimate view.
    expect(find("sort.action")[0]).toContain("onClick={p.onProcessPast}");
    expect(find("COPY.insights")[0]).toContain("onClick={p.onInsights}");
    expect(find("COPY.done")[0]).toContain("onClick={p.onDone}");
    expect(find("aria-label={COPY.skipSetup}")[0]).toContain("onClick={p.onSkip}");
  });

  it("the container maps each handler to the right act", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain('onChooseOwn={() => onOpenAutomation("ai-settings")}');
    expect(src).toContain('onInsights={() => onOpenAutomation("analytics")}');
    expect(src).toContain('onProcessPast={() => onOpenAutomation("ai-settings", pastFrom)}');
    expect(src.match(/installRecommendedRules\(RULES_API, account\.id\)/g)).toHaveLength(1);
    expect(src).toContain("onRecommended={() => void recommended()}");
  });

  it("is not a modal", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).not.toMatch(/Modal|fixed inset-0/);
  });
});

// ── The page and the path to Process past emails ───────────────────────────

describe("the page wiring", () => {
  const page = codeOnly(read("page.tsx"));

  it("draws the rules step for the mailbox in view, where the import panel drew", () => {
    expect(page).toMatch(
      /\{selectedAccount && setupStage === "rules" && \(\s*<OnboardingRulesStep\s+key=\{selectedAccount\.id\}\s+account=\{selectedAccount\}\s+onOpenAutomation=\{openFromSetup\}\s+onFinished=\{\(updated\) => \{\s*replaceAccount\(updated\);\s*void refreshAccounts\(\);\s*\}\}/,
    );
    // "<OnboardingPanel" alone: an indexOf of -1 would pass this check with
    // no panel at all. Since EM-S9 the panel is the one first-import surface
    // in the mail pane, and FirstSyncBanner is gone.
    expect(page.indexOf("<OnboardingPanel")).toBeGreaterThan(-1);
    expect(page.indexOf("<OnboardingRulesStep")).toBeGreaterThan(page.indexOf("<OnboardingPanel"));
    expect(page.indexOf("<OnboardingRulesStep")).toBeLessThan(page.indexOf("<EmailToolbar />"));
  });

  it("only the setup passes a Process past date, and every other way in clears it", () => {
    expect(page).toMatch(
      /const openFromSetup = useCallback\(\s*\(feature: AutomationFeature, pastFrom: string \| null = null\) => \{\s*setProcessPastFrom\(pastFrom\);\s*setAutomationFeature\(feature\);/,
    );
    expect(page).toMatch(/const handleOpenAutomation = useCallback\(\s*\(feature: AutomationFeature\) => \{\s*setProcessPastFrom\(null\);/);
    expect(page).toMatch(/onNavigate=\{\(feature\) => \{\s*setProcessPastFrom\(null\);\s*setAutomationFeature\(feature\);/);
    expect(page).toContain("processPastFrom={processPastFrom}");
  });

  it("the date reaches the Process past dialog as its start", () => {
    const view = codeOnly(read("components/automation/AutomationView.tsx"));
    expect(view).toMatch(/<AISettingsView[\s\S]*?processPastFrom=\{processPastFrom\}/);
    const settings = codeOnly(read("components/automation/AISettingsView.tsx"));
    expect(settings).toMatch(/<RulesTab[\s\S]*?processPastFrom=\{processPastFrom\}/);
    const rules = codeOnly(read("components/automation/ai-settings/RulesTab.tsx"));
    expect(rules).toContain("const [showPast, setShowPast] = useState(() => !!processPastFrom);");
    expect(rules).toMatch(/<ProcessPastEmailsDialog[\s\S]*?initialStart=\{processPastFrom\}/);
    expect(rules).toContain("const [start, setStart] = useState(initialStart ?? isoDaysAgo(7));");
  });
});

// ── EM-T6d part 2, fix round 1 ─────────────────────────────────────────────

/** The `disabled` ATTRIBUTE. The class string also holds `disabled:opacity-50`. */
const DISABLED = /(?:^|\s)disabled=""/;

describe("the switch draws what is stored (fix round 1, P1)", () => {
  const sw = (out: string) => buttons(out).filter((b) => b.attrs.includes('role="switch"'));

  it("ON when the stored value is ON, after a remount", () => {
    const s1 = sw(view({ phase: "ready", draft: { state: "ready", on: true } }));
    expect(s1).toHaveLength(1);
    expect(s1[0].attrs).toContain('aria-checked="true"');
    expect(s1[0].attrs).not.toMatch(DISABLED);
  });

  it("disabled while the read runs", () => {
    const out = view({ phase: "ready", draft: { state: "loading" } });
    expect(sw(out)[0].attrs).toMatch(DISABLED);
    expect(sw(out)[0].attrs).toContain('aria-checked="false"');
  });

  it("disabled with a short error when the read fails", () => {
    const out = view({ phase: "ready", draft: { state: "failed" } });
    expect(sw(out)[0].attrs).toMatch(DISABLED);
    expect(out).toContain(RULES_STEP_COPY.draftReadFailed);
    expect(out).not.toContain(RULES_STEP_COPY.draftNote);
  });
});

describe("the switch needs an enabled reply rule (fix round 1, P2)", () => {
  it("matches the gateway's reply rule: the system type or the name", () => {
    expect(isReplyRule({ name: "Needs Reply", system_type: null })).toBe(true);
    expect(isReplyRule({ name: "  To Reply ", system_type: null })).toBe(true);
    expect(isReplyRule({ name: "Reply", system_type: null })).toBe(true);
    expect(isReplyRule({ name: "Anything", system_type: "to_reply" })).toBe(true);
    expect(isReplyRule({ name: "Anything", system_type: "REPLY" })).toBe(true);
    expect(isReplyRule({ name: "Newsletter", system_type: "NEWSLETTER" })).toBe(false);
    expect(isReplyRule({ name: "Needs Reply soon", system_type: null })).toBe(false);
  });

  it("needs the reply rule enabled", () => {
    expect(hasEnabledReplyRule([{ enabled: true, name: "Newsletter", system_type: null }])).toBe(false);
    expect(hasEnabledReplyRule([{ enabled: false, name: "Needs Reply", system_type: null }])).toBe(false);
    expect(hasEnabledReplyRule([{ enabled: true, name: "Needs Reply", system_type: null }])).toBe(true);
    expect(hasEnabledReplyRule(null)).toBe(false);
  });

  it("mirrors _REPLY_SYSTEM_TYPES and _REPLY_RULE_NAMES of rules.py exactly", () => {
    const py = readFileSync(
      join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/email/automation/rules.py"),
      { encoding: "utf-8" },
    );
    const tuple = (name: string) => {
      const m = py.match(new RegExp(`^${name} = \\(([^)]*)\\)`, "m"));
      expect(m, name).not.toBeNull();
      return [...m![1].matchAll(/"([^"]*)"/g)].map((x) => x[1]);
    };
    expect([...REPLY_SYSTEM_TYPES]).toEqual(tuple("_REPLY_SYSTEM_TYPES"));
    expect([...REPLY_RULE_NAMES]).toEqual(tuple("_REPLY_RULE_NAMES"));
  });

  it("with no reply rule: no switch, and one line that names the Needs Reply rule", () => {
    const out = view({ phase: "ready", replyRule: false });
    expect(buttons(out).filter((b) => b.attrs.includes('role="switch"'))).toEqual([]);
    expect(out).toContain(RULES_STEP_COPY.draftNeedsReplyRule.replace(/"/g, "&quot;"));
    expect(RULES_STEP_COPY.draftNeedsReplyRule).toContain('"Needs Reply"');
  });

  it("the container decides it from the rules it read, in one helper", () => {
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("replyRule={hasEnabledReplyRule(rules)}");
    expect(src).not.toMatch(/needs reply|to_reply|system_type\s*===/i);
  });
});

describe("the Process past date is cleared after first use (fix round 1, P2)", () => {
  it("the page clears it when the Rules tab reports the dialog open", () => {
    const page = codeOnly(read("page.tsx"));
    expect(page).toContain("onProcessPastOpened={() => setProcessPastFrom(null)}");
    expect(codeOnly(read("components/automation/AutomationView.tsx"))).toMatch(
      /<AISettingsView[\s\S]*?onProcessPastOpened=\{onProcessPastOpened\}/,
    );
    expect(codeOnly(read("components/automation/AISettingsView.tsx"))).toMatch(
      /<RulesTab[\s\S]*?onProcessPastOpened=\{onProcessPastOpened\}/,
    );
  });

  it("the Rules tab reports it once, after it opened the dialog from the date", () => {
    const rules = codeOnly(read("components/automation/ai-settings/RulesTab.tsx"));
    expect(rules).toMatch(
      /const pastReported = useRef\(false\);\s*useEffect\(\(\) => \{\s*if \(!processPastFrom \|\| pastReported\.current\) return;\s*pastReported\.current = true;\s*onProcessPastOpened\?\.\(\);\s*\}, \[processPastFrom, onProcessPastOpened\]\);/,
    );
  });
});

describe("Done writes the server's account into the store (fix round 1, P3)", () => {
  it("replaceAccount swaps that one account by id", () => {
    const a = { id: "a", emailAddress: "a@x.test", onboardingDone: false } as EmailAccount;
    const b = { id: "b", emailAddress: "b@x.test", onboardingDone: false } as EmailAccount;
    useEmailStore.setState({ accounts: [a, b] });
    useEmailStore.getState().replaceAccount({ ...a, onboardingDone: true });
    const after = useEmailStore.getState().accounts;
    expect(after.map((x) => x.id)).toEqual(["a", "b"]);
    expect(after[0].onboardingDone).toBe(true);
    expect(after[1]).toBe(b);
    expect(onboardingStage({ ...IMPORTED, ...after[0] })).toBeNull();
  });

  it("the store write comes before the re-read, so a failed re-read cannot bring the step back", () => {
    const page = codeOnly(read("page.tsx"));
    expect(page).toMatch(/onFinished=\{\(updated\) => \{\s*replaceAccount\(updated\);\s*void refreshAccounts\(\);/);
  });
});

describe("the recommended rules (fix round 1, P3)", () => {
  it("is disabled while it installs", () => {
    const b = buttons(view({ phase: "choose", busy: "install" })).find((x) => x.text === "Use the recommended rules");
    expect(b).toBeDefined();
    expect(b!.attrs).toMatch(DISABLED);
    expect(buttons(view({ phase: "choose" })).find((x) => x.text === "Use the recommended rules")!.attrs).not.toMatch(DISABLED);
  });

  it("when it added none and no rule is on, a line says to turn one on in AI Settings", () => {
    expect(view({ phase: "choose", installedNone: true })).toContain(RULES_STEP_COPY.noneAdded);
    expect(view({ phase: "choose", installedNone: false })).not.toContain(RULES_STEP_COPY.noneAdded);
    expect(RULES_STEP_COPY.noneAdded).toMatch(/Turn on a rule in AI Settings/);
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("installedNone={installTried && installed === 0}");
  });
});

describe("no sort action when nothing was imported (fix round 1, item 7)", () => {
  const since = "2026-07-05T12:00:00Z";

  it("with EM-T6b: a finished import with no imported row offers nothing", () => {
    expect(processPastFrom({ importSince: since, importPhase: "done", importCount: null }, NOW)).toBeNull();
    expect(processPastFrom({ importSince: since, importPhase: "done", importCount: 0 }, NOW)).toBeNull();
    expect(processPastFrom({ importSince: since, importPhase: "done", importCount: 120 }, NOW)).toBe("2026-07-05");
  });

  it("before EM-T6b (no phase): only the one-day rule applies", () => {
    expect(processPastFrom({ importSince: since }, NOW)).toBe("2026-07-05");
  });
});

// ── EM-S10: the count before the sort (§14.4.7, §14.6.10, D-EM-59) ─────────

describe("the estimate line before the sort (EM-S10)", () => {
  const ready = (over: Partial<typeof ESTIMATE> = {}): SortEstimate => ({
    state: "ready",
    estimate: { ...ESTIMATE, ...over },
  });
  const sortButton = (out: string) =>
    buttons(out).find(
      (b) =>
        b.text === "Sort my imported mail" ||
        b.text.startsWith("Sort the next") ||
        b.text === RULES_STEP_COPY.sortChooseRange,
    );

  it("shows the count of AI calls with the sort action", () => {
    const out = view({ phase: "ready", sort: ready() });
    expect(out).toContain("Sorting it takes 340 AI calls, one for each message.");
    expect(sortButton(out)!.attrs).not.toMatch(DISABLED);
    expect(sortEstimateView(ready({ will_process: 1, eligible: 1 })).line).toBe("Sorting it takes 1 AI call.");
  });

  it("the member sees the count before any sort starts: the action waits for the read", () => {
    const out = view({ phase: "ready", sort: { state: "loading" } });
    expect(out).toContain(RULES_STEP_COPY.sortCounting);
    expect(sortButton(out)!.attrs).toMatch(DISABLED);
    expect(out).not.toMatch(/AI calls?,/);
    // The container reads the status and the estimate for the import range,
    // and the button is disabled unless the view enables it.
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("readSortState(RULES_API, account.id, pastFrom, new Date())");
    expect(src).toContain("estimateSort: (accountId, startDate) => processPastEstimate({ accountId, startDate })");
    expect(src).toContain("sortStatus: getProcessPastStatus");
    expect(src).toContain("disabled={locked || !sort.enabled}");
    expect(src).toMatch(/useEffect\(\(\) => \{\s*if \(phase !== "ready" \|\| !pastFrom\) return;/);
  });

  it("a failed count keeps the action disabled and offers Count again (fix round 1, G1)", async () => {
    const failing = { estimateSort: async () => Promise.reject(new Error("503")) };
    expect(await readSortEstimate(failing, "acc-1", "2026-07-05")).toEqual({ state: "failed" });
    const v = sortEstimateView({ state: "failed" });
    expect(v.enabled).toBe(false);
    expect(v.retry).toBe(true);
    let tries = 0;
    const out = view({ phase: "ready", sort: { state: "failed" }, onRetrySort: () => (tries += 1) });
    expect(out).toContain(RULES_STEP_COPY.sortCountFailed);
    expect(sortButton(out)!.attrs).toMatch(DISABLED);
    const retry = buttons(out).find((b) => b.text === RULES_STEP_COPY.sortRetry);
    expect(retry).toBeDefined();
    expect(retry!.attrs).not.toMatch(DISABLED);
    // Only `failed` draws the retry.
    expect(buttons(view({ phase: "ready", sort: ready() })).map((b) => b.text)).not.toContain(RULES_STEP_COPY.sortRetry);
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("onRetrySort={() => setSortTry((n) => n + 1)}");
    expect(src).toMatch(/\[phase, account\.id, pastFrom, sortTry, sortingNow\]/);
    expect(tries).toBe(0);
  });

  it("only a count enables the action: no state without one does", () => {
    const states: SortEstimate[] = [{ state: "loading" }, { state: "failed" }, { state: "running" }];
    for (const s of states) expect(sortEstimateView(s).enabled, s.state).toBe(false);
    expect(sortEstimateView(ready()).enabled).toBe(true);
  });

  it("reads the status first, then the estimate from the start of the import", async () => {
    const { api, calls } = fakeApi(SETTINGS);
    expect(await readSortState(api, "acc-1", "2026-07-05", NOW)).toEqual({ state: "ready", estimate: ESTIMATE });
    expect(calls).toEqual([
      ["sortStatus", "acc-1"],
      ["estimateSort", ["acc-1", "2026-07-05"]],
    ]);
    // A failed status read counts as no run: the route refuses a second run.
    const noStatus = { ...api, sortStatus: async () => Promise.reject(new Error("503")) };
    expect((await readSortState(noStatus, "acc-1", "2026-07-05", NOW)).state).toBe("ready");
  });

  it("a run that is still going shows Sorting with no offer, and polls (fix round 1, G2)", async () => {
    const v = sortEstimateView({ state: "running" });
    expect(v.line).toBe(RULES_STEP_COPY.sortRunning);
    expect(v.line.startsWith("Sorting…")).toBe(true);
    expect(v.action).toBeNull();
    const out = view({ phase: "ready", sort: { state: "running" } });
    expect(out).toContain("Sorting…");
    expect(sortButton(out)).toBeUndefined();
    expect(sortPollDelay({ state: "running" })).toBe(SORT_POLL_MS);
    for (const s of [{ state: "loading" }, { state: "failed" }, ready()] as SortEstimate[]) {
      expect(sortPollDelay(s)).toBeNull();
    }
  });

  it("when the run turns done, the next read gives the estimate again", async () => {
    const statuses = ["running", "running", "done"];
    const calls: string[] = [];
    const api = {
      sortStatus: async () => {
        calls.push("status");
        return { status: statuses.shift() as "running" | "done" };
      },
      estimateSort: async () => {
        calls.push("estimate");
        return { ...ESTIMATE, eligible: 120, will_process: 120 };
      },
    };
    const reads: SortEstimate[] = [];
    let s = await readSortState(api, "acc-1", "2026-07-05", NOW);
    reads.push(s);
    while (sortPollDelay(s) !== null) {
      s = await readSortState(api, "acc-1", "2026-07-05", NOW);
      reads.push(s);
    }
    expect(reads.map((r) => r.state)).toEqual(["running", "running", "ready"]);
    expect(calls).toEqual(["status", "status", "status", "estimate"]);
    expect(sortEstimateView(s).line).toBe("Sorting it takes 120 AI calls, one for each message.");
    // The container polls on that delay and clears the timer.
    const src = codeOnly(read("components/OnboardingRulesStep.tsx"));
    expect(src).toContain("const wait = sortPollDelay(s);");
    expect(src).toContain("if (wait !== null) timer = setTimeout(read, wait);");
    expect(src).toContain("if (timer) clearTimeout(timer);");
  });

  it("capped: says what one run sorts, and offers the next run after this one", () => {
    const capped = ready({ eligible: 2500, will_process: 1000, capped: true, limit: 1000 });
    const v = sortEstimateView(capped, "en-US");
    expect(v.line).toBe("Sorting it takes 1,000 AI calls, one for each message.");
    expect(v.capLine).toBe(
      "One run sorts 1,000 messages, the oldest first. " +
        "1,500 more wait. After this run ends, this step offers the next run.",
    );
    expect(v.action).toBe("Sort the next 1,000 messages");
    const out = view({ phase: "ready", sort: capped });
    expect(out).toContain("One run sorts");
    const b = buttons(out).find((x) => x.text.startsWith("Sort the next"));
    expect(b).toBeDefined();
    expect(b!.attrs).not.toMatch(DISABLED);
  });

  it("after a capped run, the next read offers the rest", () => {
    const after = sortEstimateView(ready({ eligible: 1500, will_process: 1000, capped: true, limit: 1000 }), "en-US");
    expect(after.action).toBe("Sort the next 1,000 messages");
    expect(after.capLine).toContain("500 more wait.");
    const last = sortEstimateView(ready({ eligible: 500, will_process: 500, capped: false }), "en-US");
    expect(last.action).toBe(RULES_STEP_COPY.processPast);
    expect(last.capLine).toBeNull();
  });

  it("the size of a run comes from the answer, never from a constant", () => {
    const v = sortEstimateView(ready({ eligible: 3000, will_process: 2000, capped: true, limit: 2000 }), "en-US");
    expect(v.capLine).toContain("One run sorts 2,000 messages");
    expect(v.capLine).toContain("1,000 more wait");
  });

  it("a range wider than one run says so before the dialog opens (fix round 1, G4)", async () => {
    expect(sortSpanDays("2026-10-03", NOW)).toBe(1);
    expect(sortSpanDays("2025-10-03", NOW)).toBe(366);
    expect(sortSpanDays("2025-10-02", NOW)).toBe(367);
    const { api, calls } = fakeApi(SETTINGS);
    expect(await readSortState(api, "acc-1", "2025-10-03", NOW)).toEqual({ state: "ready", estimate: ESTIMATE });
    calls.length = 0;
    expect(await readSortState(api, "acc-1", "2025-10-02", NOW)).toEqual({ state: "tooWide", days: 367 });
    // No count is read for a range that the dialog would refuse.
    expect(calls).toEqual([["sortStatus", "acc-1"]]);
    const v = sortEstimateView({ state: "tooWide", days: 400 }, "en-US");
    expect(v.line).toContain("Your imported mail covers 400 days. One run covers at most 366 days.");
    expect(v.line).not.toMatch(/AI calls?,/);
    expect(v.action).toBe(RULES_STEP_COPY.sortChooseRange);
    const out = view({ phase: "ready", sort: { state: "tooWide", days: 400 } });
    expect(out).toContain("One run covers at most 366 days");
  });

  it("the cap mirrors runner.py, and the dialog reads the same constant", () => {
    const runner = readFileSync(
      join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/email/automation/runner.py"),
      "utf-8",
    );
    const m = runner.match(/^_PROCESS_PAST_MAX_SPAN_DAYS = (\d+)$/m);
    expect(m).not.toBeNull();
    expect(PROCESS_PAST_MAX_SPAN_DAYS).toBe(Number(m![1]));
    const tab = codeOnly(read("components/automation/ai-settings/RulesTab.tsx"));
    expect(tab).toContain("const PAST_MAX_SPAN_DAYS = PROCESS_PAST_MAX_SPAN_DAYS;");
  });

  it("nothing left to sort: no sort action, and a plain line", () => {
    const done = view({ phase: "ready", sort: ready({ eligible: 0, will_process: 0 }) });
    expect(sortButton(done)).toBeUndefined();
    expect(done).toContain(RULES_STEP_COPY.sortDone);
    const none = view({ phase: "ready", sort: ready({ in_range: 0, eligible: 0, will_process: 0 }) });
    expect(none).toContain(RULES_STEP_COPY.sortNothing);
  });

  it("no estimate line without imported mail, and no word names a model", () => {
    const out = view({ phase: "ready", pastFrom: null, sort: { state: "loading" } });
    expect(out).not.toContain(RULES_STEP_COPY.sortCounting);
    const states: SortEstimate[] = [
      { state: "loading" },
      { state: "failed" },
      { state: "running" },
      { state: "tooWide", days: 500 },
      ready(),
      ready({ capped: true, eligible: 5000, will_process: 1000 }),
      ready({ eligible: 0, will_process: 0 }),
    ];
    for (const s of states) {
      const v = sortEstimateView(s);
      expect([v.line, v.capLine, v.action].join(" ")).not.toMatch(/model/i);
    }
  });
});

// ── EM-S10 fix round 1 (G1): the Process past emails dialog ────────────────

describe("the Process past emails dialog never starts without a count (G1)", () => {
  const tab = codeOnly(read("components/automation/ai-settings/RulesTab.tsx"));
  const dialog = tab.slice(tab.indexOf("function ProcessPastEmailsDialog("));

  it("the Process button is disabled while no count shows", () => {
    expect(dialog).toContain("disabled={busy || tooWide || !start || estimating || !estimate}");
    // One run button in the dialog, and it calls `run`.
    expect(dialog.match(/onClick=\{run\}/g)).toHaveLength(1);
  });

  it("a failed count says so and offers Count again", () => {
    expect(dialog).toContain("setEstimateFailed(true);");
    expect(dialog).toMatch(/estimateFailed \? \([\s\S]*?Count again/);
    expect(dialog).toContain("onClick={() => setEstimateTry((n) => n + 1)}");
    expect(dialog).toMatch(/\[accountId, start, end, includeRead, skipProcessed, tooWide, estimateTry\]/);
  });

  it("the number shows on the Process button", () => {
    expect(dialog).toMatch(/`Process \$\{estimate\.will_process\.toLocaleString\(\)\} email/);
  });
});
