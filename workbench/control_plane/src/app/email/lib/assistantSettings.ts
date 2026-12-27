// WS-17 EM-T7 — what the AI settings tab draws for automatic reply drafting.
//
// Spec: `project-docs/specs/email_app_master_plan.md` §10.2 D-EM-6 and §10.4
// EM-T7. Automatic reply drafting is OFF for a new mailbox. A member turns it
// on in AI settings.
//
// The server owns the default: `GET /email/assistant/settings` answers
// `draft_replies: false` for a mailbox with no settings row. This module is the
// client half, so the switch reads OFF unless the server said `true`. A body
// with the field absent, or a value that is not `true`, draws OFF.
//
// It lives in `lib/` because vitest here runs in the node environment and
// cannot render `SettingsTab.tsx`. `assistantSettings.test.ts` runs this
// function over the fixture that the gateway test also reads, and scans the
// tab for the call.
import type { AssistantSettings, AssistantSettingsSave } from "./types";

/**
 * The tier of the email chat when the tier policy does not cover the
 * email-assistant (D-EM-61). Our code picks it, and no member does. The
 * gateway's `EMAIL_TASK_TIERS["chat"]` holds the same value. A covered agent
 * gets no model at all (`governedModelProps`, D90).
 */
export const EMAIL_CHAT_TIER = "tier-powerful";

/**
 * The line under the Auto-run switch (WS-17 EM-G11c2,
 * `email_app_master_plan.md` §12.3.13.7 item 6). Product copy, word for word
 * from the spec. `assistantSettings.test.ts` pins the words and scans
 * `SettingsTab.tsx` for the use.
 */
export const AUTO_RUN_AI_LINE =
  "An AI model reads each new message to choose the rule that matches. Each action is one that you set.";

/**
 * What the Auto-run switch controls (WS-17 EM-G11c2 fix round 1, P1). OFF
 * stops more than the rules: the background Reply Zero labels and the sorting
 * sweep obey it too (§12.3.13.7, G3 and G4). A member's own action still runs.
 */
export const AUTO_RUN_DESCRIPTION =
  "Runs your enabled rules on new inbox mail as it arrives, and keeps the Reply Zero labels and the sorting sweep up to date. " +
  "Turn it off to stop all three on new mail. Your rules still apply when you run them yourself or process past emails.";

/**
 * The settings with no choice marker: not `auto_run_choice` (task 2305,
 * `email_app_master_plan.md` §12.3.13.7) and not `insights_choice` (task
 * 6933). The settings screen keeps this as its state, and each save of
 * another field sends it. So a later save cannot carry the marker of an
 * earlier act.
 */
export function withoutAutoRunChoice(s: AssistantSettingsSave): AssistantSettings {
  const { auto_run_choice: _autoRun, insights_choice: _insights, ...rest } = s;
  void _autoRun;
  void _insights;
  return rest;
}

/**
 * The line of the Insights row (task 6933). The job reads Inbox and Archive
 * mail with its files (`insights_job._SKIP_CASE`), history too (D-EM-76).
 */
export const INSIGHTS_DESCRIPTION =
  "An AI model reads the mail and files in Inbox and Archive, and saves facts such as invoices and due dates. " +
  "It reads imported older mail too. This can use AI credits. When you turn it off, the saved facts stay.";

/** True only when the server says that Insights exists here. A body with no
 *  answer hides the row. */
export function insightsRowShown(
  settings: Partial<Pick<AssistantSettings, "insights_available">> | null | undefined,
): boolean {
  return settings?.insights_available === true;
}

/**
 * The body of the member's own Insights act: the switch in AI settings. It
 * sets `insights_enabled` and adds the marker `insights_choice`, so the
 * server stores and stamps the choice. No other save sends the marker.
 */
export function insightsChoiceBody(s: AssistantSettingsSave, on: boolean): AssistantSettingsSave {
  return { ...withoutAutoRunChoice(s), insights_enabled: on, insights_choice: true };
}

/**
 * Saves the member's Insights choice. It never throws. `enabled` is the choice
 * that the server stored, and it is null after a refusal. The caller changes
 * only that field (`withInsightsChoice`), because a save of another setting can
 * run at the same time.
 */
export async function saveInsightsChoice(
  stored: AssistantSettings,
  on: boolean,
  save: (next: AssistantSettingsSave) => Promise<AssistantSettings>,
): Promise<{ enabled: boolean | null; error: string | null }> {
  try {
    const answer = await save(insightsChoiceBody(stored, on));
    return { enabled: answer.insights_enabled === true, error: null };
  } catch (e) {
    return { enabled: null, error: insightsErrorText(e) };
  }
}

/** The line that the Insights row shows after a refused save. */
export function insightsErrorText(error: unknown): string {
  const status = (error as { status?: number } | null)?.status;
  return status === 403 || status === 404
    ? "Only a member who manages this mailbox can change this."
    : "The change was not saved. Try again.";
}

/** The live settings with the stored Insights choice, and no other change. A
 *  null choice, or the settings of another mailbox, stay as they are. */
export function withInsightsChoice(
  now: AssistantSettings | null,
  accountId: string,
  enabled: boolean | null,
): AssistantSettings | null {
  if (!now || enabled === null || now.account_id !== accountId) return now;
  return { ...now, insights_enabled: enabled };
}

/**
 * Sends the saves of one screen one after the other, in the order of the
 * clicks. Each save holds the whole settings object. So two saves that run at
 * the same time can reach the server out of order, and the older object then
 * writes over the newer one.
 */
export function createSaveQueue(): <T>(save: () => Promise<T>) => Promise<T> {
  let last: Promise<unknown> = Promise.resolve();
  return <T>(save: () => Promise<T>): Promise<T> => {
    const next = last.then(save, save);
    last = next.catch(() => {});
    return next;
  };
}

/**
 * The body of the member's own Auto-run act: the switch in AI settings, the
 * switch and Done of setup, and "Turn on" of the notice. It sets `auto_run`
 * and adds the marker `auto_run_choice`, so the server stamps the choice. No
 * other save sends the marker.
 */
export function autoRunChoiceBody(s: AssistantSettingsSave, on: boolean): AssistantSettingsSave {
  return { ...withoutAutoRunChoice(s), auto_run: on, auto_run_choice: true };
}

/**
 * The body that `SettingsTab.tsx` `persist` sends. It drops the marker,
 * unless the caller is the Auto-run switch (`autoRunChoice`). Then it is the
 * body of that act, with the value of `auto_run` in `next`.
 */
export function settingsSaveBody(
  next: AssistantSettingsSave,
  autoRunChoice: boolean,
): AssistantSettingsSave {
  return autoRunChoice ? autoRunChoiceBody(next, next.auto_run) : withoutAutoRunChoice(next);
}

/** True only when the server stored `draft_replies: true` for the mailbox. */
export function autoDraftRepliesOn(
  settings: Partial<Pick<AssistantSettings, "draft_replies">> | null | undefined,
): boolean {
  return settings?.draft_replies === true;
}
