/**
 * The Insights switch of a mailbox (task 6933, EM-T14d-2a,
 * `email_app_master_plan.md` §13.9.4). Insights is ON by default and costs AI
 * credits. So the row says both, it shows only where Insights exists, and only
 * the switch sends the marker `insights_choice`.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { InsightsCard } from "../components/automation/ai-settings/SettingsTab";
import {
  INSIGHTS_DESCRIPTION,
  autoRunChoiceBody,
  insightsChoiceBody,
  insightsRowShown,
  saveInsightsChoice,
  settingsSaveBody,
  withoutAutoRunChoice,
} from "./assistantSettings";
import { offerBody, undoBody } from "./followUpOffer";
import { patchBody } from "./signatureSave";
import type { AssistantSettings, AssistantSettingsSave } from "./types";

const STORED = {
  account_id: "a1",
  about: "",
  auto_run: true,
  insights_enabled: true,
  insights_available: true,
  follow_up_awaiting_days: 0,
} as AssistantSettings;

const SENT = { ...STORED, insights_enabled: false, insights_choice: true } as AssistantSettingsSave;

describe("the row shows only where Insights exists", () => {
  it("shows for true, and for nothing else", () => {
    expect(insightsRowShown({ insights_available: true })).toBe(true);
    expect(insightsRowShown({ insights_available: false })).toBe(false);
    expect(insightsRowShown({})).toBe(false);
    expect(insightsRowShown(null)).toBe(false);
    expect(insightsRowShown(undefined)).toBe(false);
  });
});

describe("only the switch sends the marker", () => {
  it("sends the value and the marker", () => {
    for (const on of [true, false]) {
      expect(insightsChoiceBody(STORED, on)).toMatchObject({ insights_enabled: on, insights_choice: true });
    }
    expect(insightsChoiceBody(STORED, false)).not.toHaveProperty("auto_run_choice");
  });

  it("drops the marker from each other save", () => {
    const bodies = [
      withoutAutoRunChoice(SENT),
      settingsSaveBody(SENT, false),
      settingsSaveBody(SENT, true),
      autoRunChoiceBody(SENT, true),
      offerBody(SENT),
      undoBody(SENT, { follow_up_awaiting_days: 0, follow_up_days: 0, follow_up_auto_draft: false }),
      patchBody(withoutAutoRunChoice(SENT), { about: "x" }),
    ];
    for (const body of bodies) expect(body).not.toHaveProperty("insights_choice");
  });
});

describe("the save of the choice", () => {
  it("keeps the answer of the server, with no marker", async () => {
    const sent: AssistantSettingsSave[] = [];
    const got = await saveInsightsChoice(STORED, false, async (next) => {
      sent.push(next);
      return next;
    });
    expect(sent).toEqual([insightsChoiceBody(STORED, false)]);
    expect(got.error).toBeNull();
    expect(got.settings.insights_enabled).toBe(false);
    expect(got.settings).not.toHaveProperty("insights_choice");
  });

  it("keeps the stored choice after a refusal, and names the reason", async () => {
    const got = await saveInsightsChoice(STORED, false, async () => {
      throw new Error("Not found");
    });
    expect(got).toEqual({ settings: STORED, error: "Not found" });
  });
});

describe("the row", () => {
  const html = (enabled: boolean, busy = false) =>
    renderToStaticMarkup(createElement(InsightsCard, { enabled, busy, onChange: () => {} }));

  it("says what Insights reads, older mail too, and that it can cost", () => {
    expect(INSIGHTS_DESCRIPTION).toContain("Inbox and Archive");
    expect(INSIGHTS_DESCRIPTION).toContain("It reads imported older mail too.");
    expect(INSIGHTS_DESCRIPTION).toContain("This can use AI credits.");
    expect(INSIGHTS_DESCRIPTION).toContain("When you turn it off, the saved facts stay.");
    expect(html(true)).toContain(INSIGHTS_DESCRIPTION);
  });

  it("draws the kit switch with its state and its name", () => {
    expect(html(true)).toMatch(/role="switch"[^>]*aria-checked="true"|aria-checked="true"[^>]*role="switch"/);
    expect(html(false)).toContain('aria-checked="false"');
    expect(html(true)).toContain('aria-label="Insights"');
    expect(html(true, true)).toContain("disabled");
  });
});

describe("SettingsTab wiring", () => {
  const src = readFileSync(
    join(__dirname, "..", "components", "automation", "ai-settings", "SettingsTab.tsx"),
    { encoding: "utf-8" },
  )
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:"'`])\/\/.*$/gm, "$1");

  it("draws the row only through insightsRowShown", () => {
    expect(src.match(/<InsightsCard\b/g)).toHaveLength(1);
    expect(src).toMatch(/\{insightsRowShown\(s\) && \(\s*<InsightsCard\b/);
    expect(src).toContain("enabled={s.insights_enabled === true}");
  });

  it("saves through saveInsightsChoice, and nothing else in the tab does", () => {
    expect(src).toContain("onChange={(v) => void chooseInsights(v)}");
    expect(src).toContain("await saveInsightsChoice(settings, on, saveAssistantSettings)");
    expect(src).not.toContain("insights_choice");
  });
});
