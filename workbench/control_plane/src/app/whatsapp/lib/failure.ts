import { describeFailure, detailText } from "@/lib/apiError";

/** The words of a failed call in the WhatsApp pages (task 7466).
 *
 *  The gateway names the reason in `detail`, and that text wins. These words are for
 *  an answer with no reason, and none of them shows an HTTP number. They never say
 *  that nothing was sent, because a send can fail after Meta took the message. So a
 *  bare 5xx never says "try again" alone: the proxy answers 502 also when a slow send
 *  passed its time limit, and a second send can then reach the customer twice. */
export const UNCLEAR =
  "Something went wrong on our side. Check what was saved or sent before you try again.";
export const NO_ANSWER =
  "We got no answer. Check your connection, and check what was saved or sent before you try again.";

/** The proxy of this app sends this as the detail when it cannot reach the gateway. */
const PROXY_DOWN = "gateway unreachable";

export function failureWords(status: number, detail?: unknown): string {
  const said = detailText(detail);
  if (said && said !== PROXY_DOWN) return said;
  if (said || status >= 500) return UNCLEAR;
  const words = describeFailure(status);
  return words.includes(`(${status})`) ? UNCLEAR : words;
}

/** True for words that name no reason, so a screen can use its own sentence. */
export function namesNoReason(words: string): boolean {
  return !words || words === UNCLEAR || words === NO_ANSWER;
}
