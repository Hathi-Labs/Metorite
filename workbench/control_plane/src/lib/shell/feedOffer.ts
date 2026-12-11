/**
 * PW-1 (Metorite task 5787, `proactive_agent.md` §13.6). The tap of the one
 * offer "Draft follow-ups for me" on My Day, and its Undo.
 *
 * It follows `runMenuAct` (`feedState.ts`): the card hides at once, a tap
 * that lands keeps it hidden and offers Undo, and a tap that fails shows the
 * card again with an error line. It sets no needs mark.
 *
 * The write is the email app's own settings write (`followUpOffer.ts`), so
 * the gateway checks there the grant of the mailbox. The offer itself shows only
 * to the OWNER of the mailbox (`digest.followup_threads`). The tap
 * then dismisses the card, so the offer shows once. Undo puts both settings
 * back, and then restores the card. The tap sends no mail.
 */
import type { FollowUpPrior } from "@/app/email/lib/followUpOffer";

import { type FeedAct, type FeedCard, allowCarry, forgetCarry, isOfferAct, sendable } from "./feed";
import {
  MENU_PENDING,
  type MenuDeps,
  UNDO_FAILED,
  UNDO_MS,
  menuAdd,
  menuDrop,
  postState,
  rereadFeed,
  stateItem,
} from "./feedState";

/** The error line of a tap that did not land. */
export const OFFER_FAILED = "Could not turn on follow-up drafts. Try again.";

/** The toast of a tap that landed. It says who sends. */
export const OFFER_DONE = "Mira drafts your follow-ups now. You send each one.";

/** What the tap reads and writes, so a test drives it with no network. */
export interface OfferDeps extends MenuDeps {
  /** Turn drafts on for the mailbox. It returns the prior values, and throws on a failure. */
  turnOn: (accountId: string) => Promise<FollowUpPrior>;
  /** Put the two settings back. It throws on a failure. */
  undo: (accountId: string, prior: FollowUpPrior) => Promise<void>;
}

/** Run the tap of the offer. Null for any other act. */
export async function runOfferAct(
  card: FeedCard,
  act: FeedAct,
  deps: OfferDeps,
): Promise<"done" | "failed" | null> {
  if (!isOfferAct(act)) return null;
  const id = card.signal_id;
  const account = act.act_ref as string;
  const post = deps.post ?? postState;
  const now = deps.now ?? Date.now;
  deps.setError(id, null);
  forgetCarry(id);
  deps.overlay((o) => menuAdd(o, id, MENU_PENDING));
  let prior: FollowUpPrior;
  try {
    prior = await deps.turnOn(account);
  } catch {
    allowCarry(id);
    deps.overlay((o) => menuDrop(o, id));
    deps.setError(id, OFFER_FAILED);
    return "failed";
  }
  // The offer shows once. A dismiss that does not land costs nothing: the
  // mailbox now has drafts on, so the gateway gives no offer for it.
  if (sendable(card)) await post([stateItem(card, "dismiss")]);
  const at = now();
  forgetCarry(id, at);
  deps.overlay((o) => menuAdd(o, id, at));
  (deps.reread ?? rereadFeed)();
  deps.toast({
    key: `feed-offer:${id}`,
    title: OFFER_DONE,
    action: { label: "Undo", onClick: () => void undoOfferAct(card, account, prior, deps) },
    timeout: UNDO_MS,
  });
  return "done";
}

/**
 * The Undo of the tap: both settings go back to the values the tap read,
 * and the card shows again. A failed Undo says so, and the settings stay on.
 */
export async function undoOfferAct(
  card: FeedCard,
  account: string,
  prior: FollowUpPrior,
  deps: OfferDeps,
): Promise<"done" | "failed"> {
  const id = card.signal_id;
  const post = deps.post ?? postState;
  try {
    await deps.undo(account, prior);
  } catch {
    deps.toast({ key: `feed-offer:${id}`, title: UNDO_FAILED, variant: "error" });
    return "failed";
  }
  if (sendable(card)) await post([stateItem(card, "restore")]);
  allowCarry(id);
  deps.overlay((o) => menuDrop(o, id));
  (deps.reread ?? rereadFeed)();
  return "done";
}
