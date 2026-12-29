/**
 * NDG-2 (Metorite task 7004, `proactive_reach.md` §19.2). The tap "Ask again"
 * of a chat question that got too old to answer.
 *
 * It opens the SAME chat and sends ONE fixed message, so Mira asks on a new
 * card. The send is the shell's own (`openAssistant` with `joinOnly`): the words
 * go into the named chat or into no chat. No route takes this act, so the stored
 * call of the old card never runs.
 *
 *   - It runs on a press only. Nothing here reads a URL or runs on a load, and
 *     the ask lives in the memory of the page. So a reload or Back sends nothing.
 *   - One press, one message. `asked` holds each question that this page asked
 *     again, for My Day and for the list of a new chat together.
 *   - After the send, the card is dismissed, as the offer of PW-1 is
 *     (`feedOffer.ts`). So the item leaves at once in each tab, also from the
 *     read cache. A new question has a new fingerprint, so it shows.
 *   - Words that did not go bring the card back.
 *
 * Fence: `feedAskAgain.test.ts`.
 */
import { findSession } from "@/lib/railSessions";
import type { ChatSession } from "@/lib/sessions";

import { type AskOutcome, joinOnlyTakes, openAssistant, watchAskOutcome } from "./assistant";
import { allowCarry, type FeedAct, type FeedCard, forgetCarry, isAskAgainAct, sendable } from "./feed";
import { MENU_PENDING, type MenuDeps, menuAdd, menuDrop, postState, rereadFeed, stateItem } from "./feedState";

/** The message, in the voice of the member. Fixed words: no text of a model and no name. */
export const ASK_AGAIN_MESSAGE =
  "I did not answer a question that you asked me in this chat, and it is now too old. If it still matters, please ask me again and wait for my answer.";

/** The toast when the message could not go. */
export const ASK_AGAIN_FAILED = "Could not ask again. Open the chat and write there.";

/** The questions that this page asked again: the card id, and the fingerprint of the question. */
const asked = new Map<string, string>();

/** For tests only: a page that asked nothing. */
export function resetAskedForTests(): void {
  asked.clear();
}

/** What the tap reads and writes, so a test drives it with no network and no dock. */
export interface AskAgainDeps extends Pick<MenuDeps, "overlay" | "toast" | "post" | "reread" | "now"> {
  /** The member's own chat, from this browser or from the server. */
  find?: (id: string) => Promise<ChatSession | null>;
  /** Open the chat and send the words. It returns the ask (`openAssistant`). */
  open?: typeof openAssistant;
  watch?: (seq: number, on: (outcome: AskOutcome) => void) => () => void;
}

/**
 * Run the tap. "blocked" for a question that this page asked again already, and
 * null for any other act. The answer comes when the words are on their way. The
 * rest follows the outcome of the ask.
 */
export async function runAskAgain(
  card: FeedCard,
  act: FeedAct,
  deps: AskAgainDeps,
): Promise<"asked" | "failed" | "blocked" | null> {
  if (!isAskAgainAct(act)) return null;
  const id = card.signal_id;
  const chat = act.act_ref as string;
  const question = card.state_fp ?? card.at ?? "";
  const post = deps.post ?? postState;
  const now = deps.now ?? Date.now;
  forgetCarry(id);
  if (asked.get(id) === question) {
    // An older answer still drew the card. Hide it until the next answer.
    deps.overlay((o) => (o.has(id) ? o : menuAdd(o, id, now())));
    return "blocked";
  }
  asked.set(id, question);
  deps.overlay((o) => menuAdd(o, id, MENU_PENDING));
  const giveBack = () => {
    asked.delete(id);
    allowCarry(id);
    deps.overlay((o) => menuDrop(o, id));
  };

  // The dock refuses a chat that this browser does not know yet, a room, and an
  // archived chat. So look first, and open nothing that cannot take the words.
  const found = await (deps.find ?? findSession)(chat);
  const seq = joinOnlyTakes(found)
    ? (deps.open ?? openAssistant)({ sessionId: chat, text: ASK_AGAIN_MESSAGE, joinOnly: true })
    : null;
  if (seq === null) {
    giveBack();
    deps.toast({ key: `feed-ask-again:${id}`, title: ASK_AGAIN_FAILED, variant: "error" });
    return "failed";
  }

  let closed = false;
  const settle = async (outcome: AskOutcome) => {
    if (outcome === "sent") {
      closed = true;
      // A dismiss that does not land costs little. The server drops the question
      // too, once the message is in the chat, and `asked` blocks a second send.
      if (sendable(card)) await post([stateItem(card, "dismiss")]);
      const at = now();
      forgetCarry(id, at);
      deps.overlay((o) => menuAdd(o, id, at));
      (deps.reread ?? rereadFeed)();
      return;
    }
    stop();
    // `kept`: the words wait in the box of the open chat. `lost`: no chat took them.
    if (closed && sendable(card)) await post([stateItem(card, "restore")]);
    closed = false;
    giveBack();
    (deps.reread ?? rereadFeed)();
    if (outcome === "lost") deps.toast({ key: `feed-ask-again:${id}`, title: ASK_AGAIN_FAILED, variant: "error" });
  };
  // One write at a time, so a `restore` never passes its `dismiss`.
  let queue = Promise.resolve();
  const stop = (deps.watch ?? watchAskOutcome)(seq, (outcome) => {
    queue = queue.then(() => settle(outcome)).catch(() => undefined);
  });
  return "asked";
}
