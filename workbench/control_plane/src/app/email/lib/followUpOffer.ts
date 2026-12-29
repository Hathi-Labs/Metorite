// PW-1 (Metorite task 5787, `proactive_agent.md` §13.6): the client half of
// "Draft follow-ups for me", the one offer on the `no_answer` cards of My Day.
//
// One tap sets TWO settings of ONE mailbox together: the wait
// (`follow_up_awaiting_days`, and its old alias `follow_up_days`) and the
// automatic follow-up draft (`follow_up_auto_draft`). Undo puts BOTH back to
// the values that the tap read. D131 "Act and report": the setting is the
// member's own, and Undo reverses it.
//
// The write is the email app's own settings write, `PUT
// /email/assistant/settings`. The gateway checks there the grant of the
// member, inside the tenant session (`_assert_account_owner`), so a mailbox
// id in the card is never trusted alone. The route lets a manager of a
// shared mailbox write, for the email settings. The offer on My Day does not:
// `digest.followup_threads` gives it to the OWNER of a private mailbox only. No new route exists, so the chat
// twin is the existing tool `update_assistant_settings` (chat parity).
//
// The tap sends no mail. The job then writes a DRAFT for each thread that
// waits, and the member sends each one with the email app's own Send.
//
// Pure bodies, so `feedFollowUps.test.ts` fences them with no network.
//
// ⚠️ The email client (`./api`) loads only at the tap. My Day imports this
// file, and `api.ts` reads `window.location` when it loads, which a test
// with a stubbed window does not have. It also keeps the email client out
// of My Day's first load.
import { withoutAutoRunChoice } from "./assistantSettings";
import type { AssistantSettings, AssistantSettingsSave } from "./types";

/**
 * The wait that the offer sets for a mailbox with no wait of its own. The
 * gateway keeps the same value (`digest.FOLLOW_UP_OFFER_DAYS`), and the
 * `no_answer` card uses it.
 */
export const FOLLOW_UP_OFFER_DAYS = 3;

/** The two settings that the tap changes, as the tap read them. Undo writes them back. */
export interface FollowUpPrior {
  follow_up_awaiting_days: number;
  follow_up_days: number;
  follow_up_auto_draft: boolean;
}

/** The values of the two settings now. */
export function priorOf(s: AssistantSettings): FollowUpPrior {
  return {
    follow_up_awaiting_days: s.follow_up_awaiting_days ?? 0,
    follow_up_days: s.follow_up_days ?? 0,
    follow_up_auto_draft: s.follow_up_auto_draft === true,
  };
}

/**
 * The body of the tap: the settings as read, with drafts on and a wait. A
 * wait that the member set stays. With none, the wait is
 * `FOLLOW_UP_OFFER_DAYS`. The PUT reads `follow_up_awaiting_days` first and
 * then the alias, so both carry the one value.
 */
export function offerBody(s: AssistantSettings): AssistantSettingsSave {
  const own = s.follow_up_awaiting_days > 0 ? s.follow_up_awaiting_days : 0;
  const days = own > 0 ? own : FOLLOW_UP_OFFER_DAYS;
  return {
    ...withoutAutoRunChoice(s),
    follow_up_awaiting_days: days,
    follow_up_days: days,
    follow_up_auto_draft: true,
    changed: ["follow_up_awaiting_days", "follow_up_auto_draft"],
  };
}

/**
 * The body of Undo: the settings as read NOW, with the two settings of the
 * tap put back. A change that the member made to another setting after the
 * tap stays.
 */
export function undoBody(s: AssistantSettings, prior: FollowUpPrior): AssistantSettingsSave {
  return {
    ...withoutAutoRunChoice(s), ...prior,
    changed: ["follow_up_awaiting_days", "follow_up_auto_draft"],
  };
}

/** Run the tap for one mailbox. It returns the prior values, for Undo. It throws on a failed read or write. */
export async function turnOnFollowUpDrafts(accountId: string): Promise<FollowUpPrior> {
  const { getAssistantSettings, saveAssistantSettings } = await import("./api");
  const now = await getAssistantSettings(accountId);
  const prior = priorOf(now);
  await saveAssistantSettings(offerBody(now));
  return prior;
}

/** Undo the tap: both settings go back to `prior`. It throws on a failed read or write. */
export async function undoFollowUpDrafts(accountId: string, prior: FollowUpPrior): Promise<void> {
  const { getAssistantSettings, saveAssistantSettings } = await import("./api");
  const now = await getAssistantSettings(accountId);
  await saveAssistantSettings(undoBody(now, prior));
}
