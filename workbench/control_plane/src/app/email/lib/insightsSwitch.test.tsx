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
  createSaveQueue,
  insightsChoiceBody,
  insightsRowShown,
  saveInsightsChoice,
  settingsSaveBody,
  withInsightsChoice,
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

const refusal = (status?: number) =>
  Object.assign(new Error("Not found"), status === undefined ? {} : { status });

describe("the save of the choice", () => {
  it("gives the choice that the server stored", async () => {
    const sent: AssistantSettingsSave[] = [];
    const got = await saveInsightsChoice(STORED, false, async (next) => {
      sent.push(next);
      return next;
    });
    expect(sent).toEqual([insightsChoiceBody(STORED, false)]);
    expect(got).toEqual({ enabled: false, error: null });
  });

  it("gives no choice after a refusal, and names the reason in plain words", async () => {
    for (const status of [403, 404, 500, undefined]) {
      const got = await saveInsightsChoice(STORED, false, async () => {
        throw refusal(status);
      });
      expect(got.enabled).toBeNull();
      expect(got.error).toBe(
        status === 403 || status === 404
          ? "Only a member who manages this mailbox can change this."
          : "The change was not saved. Try again.",
      );
    }
  });

  it("changes its one field, and only of the same mailbox", () => {
    const live = { ...STORED, about: "new" };
    expect(withInsightsChoice(live, "a1", false)).toEqual({ ...live, insights_enabled: false });
    expect(withInsightsChoice(live, "a1", null)).toBe(live);
    expect(withInsightsChoice(live, "a2", false)).toBe(live);
    expect(withInsightsChoice(null, "a1", false)).toBeNull();
  });
});

/**
 * Two saves at the same time: the switch, then another toggle, as
 * `SettingsTab` sends them. The fake server takes the whole object, and keeps
 * its choice when the body has no marker. The FIRST request is the slow one.
 */
describe("two saves at the same time", () => {
  async function twoSaves(refuse: boolean) {
    const server = { digest_frequency: "DAILY", insights_enabled: true };
    let calls = 0;
    const put = async (body: AssistantSettingsSave): Promise<AssistantSettings> => {
      const turns = (calls += 1) === 1 ? 20 : 1;
      for (let i = 0; i < turns; i += 1) await Promise.resolve();
      if (refuse && body.insights_choice) throw refusal(404);
      server.digest_frequency = body.digest_frequency as string;
      if (body.insights_choice) server.insights_enabled = body.insights_enabled === true;
      return { ...withoutAutoRunChoice(body), insights_enabled: server.insights_enabled };
    };
    const inTurn = createSaveQueue();
    const send = (body: AssistantSettingsSave) => inTurn(() => put(body));

    let state = { ...STORED, digest_frequency: "DAILY" } as AssistantSettings;
    const insights = saveInsightsChoice(state, false, send);
    state = patchBody(state, { digest_frequency: "OFF" });
    const digest = send(settingsSaveBody(state, false)).then((res) => {
      state = withoutAutoRunChoice(res);
    });
    const [choice] = await Promise.all([insights, digest]);
    state = withInsightsChoice(state, "a1", choice.enabled) as AssistantSettings;
    return { server, state };
  }

  it("loses neither change", async () => {
    const { server, state } = await twoSaves(false);
    expect(server).toEqual({ digest_frequency: "OFF", insights_enabled: false });
    expect(state).toMatchObject(server);
  });

  it("keeps the other change after a refused switch", async () => {
    const { server, state } = await twoSaves(true);
    expect(server).toEqual({ digest_frequency: "OFF", insights_enabled: true });
    expect(state).toMatchObject(server);
  });

  it("goes on after a save that failed", async () => {
    const inTurn = createSaveQueue();
    await expect(inTurn(async () => Promise.reject(new Error("x")))).rejects.toThrow("x");
    await expect(inTurn(async () => 2)).resolves.toBe(2);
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

  it("shows the reason of a refused save on the row", () => {
    const refused = renderToStaticMarkup(
      createElement(InsightsCard, { enabled: true, busy: false, error: "No.", onChange: () => {} }),
    );
    expect(refused).toMatch(/role="alert"[^>]*>No\.</);
    expect(html(true)).not.toContain('role="alert"');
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
    expect(src).toContain("await saveInsightsChoice(settings, on, send)");
    expect(src).toContain("setSettings((now) => withInsightsChoice(now, id, result.enabled))");
    expect(src).toContain("error={insightsError}");
    expect(src).not.toContain("insights_choice");
  });

  it("sends each save through the one queue", () => {
    expect(src.match(/saveAssistantSettings\(/g)).toEqual(["saveAssistantSettings("]);
    expect(src).toContain("inTurn(() => saveAssistantSettings(body))");
  });
});
