import { productName } from "@/lib/brand";

/**
 * The one vocabulary of card outcomes (HRD-7, spec `chat_failure_modes.md` C1).
 *
 * The server writes the text of each card outcome from ONE table,
 * `ask_tools.CARD_OUTCOMES` in `packages/acb_skills/acb_skills/ask_tools.py`.
 * Each text is "<lead>: <happened> [act] <next>". That text is for the
 * model, never for the member, so a receipt draws `memberLineOf` of it: the
 * member line of the outcome, in the second person, and the act.
 *
 * `CARD_OUTCOME_TEXTS` holds the same three parts of each row.
 * `cardOutcomes.test.ts` reads the Python table and holds the two equal, and
 * `tests/unit/test_card_outcome_vocabulary.py` reads this file.
 *
 * A card file reads the outcome of a result here, and keeps its own chip for
 * it. No card file writes a lead of its own.
 */

export type CardOutcome =
  | "approved"
  | "declined"
  | "timed out"
  | "closed by your message"
  | "no card"
  | "another member answered"
  | "parked"
  | "changed since";

/** The three parts of one row of the table. */
export interface CardOutcomeText {
  lead: string;
  happened: string;
  next: string;
}

/** Each row of the Python table, in its order. One row a line, so both
 *  fences can read it. */
export const CARD_OUTCOME_TEXTS: Readonly<Record<CardOutcome, CardOutcomeText>> = {
  approved: { lead: "Approved", happened: "the member approved the card.", next: "Do the act now, and say what it did." },
  declined: { lead: "Declined", happened: "the member said no on the card, so nothing was done. The card is closed, and no decision is open.", next: "Tell the member that it was not done. Show the card again only if the member asks for it." },
  "timed out": { lead: "Timed out", happened: "the card got no answer in time, so nothing was done. The card is closed.", next: "Tell the member that it was not done. Ask whether to show the card again." },
  "closed by your message": { lead: "Closed by your message", happened: "the member wrote in the chat while the card was open, and nothing was done.", next: "Read the member's words next, as their own chat message. If they change this act, keep each part that they do not change. Then call the tool again, so that a new card shows. If they ask about something else, answer that first. Then ask whether to show the card again." },
  "no card": { lead: "Not shown", happened: "a card cannot show here, so nothing was done.", next: `Tell the member that this needs their approval on a card. Ask them to ask for it again in the ${productName()} web app, where a card can show.` },
  "another member answered": { lead: "Answered by another member", happened: "someone other than the member who asked answered the card, so nothing was done.", next: "Tell the member that only they can approve this card. Ask whether to show it again." },
  parked: { lead: "Parked", happened: "the card waits in the chat for the member's answer, and nothing was done yet.", next: "Tell the member that the card waits for them. Do not say that it is done." },
  "changed since": { lead: "Changed since the card", happened: "the item changed after the card showed, so nothing was done.", next: "Tell the member what changed. Show a new card only if the member asks for it." },
};

const OUTCOMES = Object.keys(CARD_OUTCOME_TEXTS) as CardOutcome[];

/** The lead of each outcome, in the order of the Python table. */
export const CARD_OUTCOME_LEADS: Readonly<Record<CardOutcome, string>> = Object.fromEntries(
  OUTCOMES.map((o) => [o, CARD_OUTCOME_TEXTS[o].lead]),
) as Record<CardOutcome, string>;

/**
 * The outcome of a tool result that starts with a lead of the table and its
 * colon, or null. A result of before HRD-7 ("Cancelled — ...") gives null,
 * so each card file keeps its own match for those.
 */
export function cardOutcomeOf(text: string | null | undefined): CardOutcome | null {
  const t = (text || "").trimStart();
  return OUTCOMES.find((o) => t.startsWith(`${CARD_OUTCOME_LEADS[o]}:`)) ?? null;
}

/**
 * What the member reads for each outcome, in the second person. The text of
 * the table is for the model: it names "the member" and ends with a step for
 * the model. This line names neither. It is product copy, so only this file
 * holds it, and `cardOutcomes.test.ts` holds its keys to the Python table.
 */
export const CARD_OUTCOME_MEMBER_LINES: Readonly<Record<CardOutcome, string>> = {
  approved: "You approved the card.",
  declined: "You said no, so nothing was changed.",
  "timed out": "The card got no answer in time, so nothing was changed.",
  "closed by your message": "You wrote in the chat, so the card closed and nothing was changed.",
  "no card": "A card could not show here, so nothing was changed.",
  "another member answered": "Another member answered the card, so nothing was changed.",
  parked: "The card waits for your answer. Nothing was changed yet.",
  "changed since": "The item changed after the card showed, so nothing was changed.",
};

/**
 * Task 3978 (`email_app_master_plan.md` §18.13.1): the text of a card that the
 * member declined and then answered "Delete it" for a draft that the chat
 * saved (`ask_tools.DECLINED_DRAFT`). The lead stays "Declined", so the outcome
 * is still "declined". What happened differs: nothing was sent or saved, and
 * the act sentence says what became of the draft. So the member line never
 * says "nothing was changed" over a delete. `test_email_draft_decline.py`
 * holds the words equal to the Python ones.
 */
export const DECLINED_DRAFT: CardOutcomeText = { lead: "Declined", happened: "the member said no on the card, so nothing was sent or saved. The card is closed, and no decision is open.", next: "Tell the member what became of the draft, as the line before this step says. Do not say that the draft did not change. Show the card again only if the member asks for it." };
/** Task 3978: the member line of `DECLINED_DRAFT`, before its act sentence. */
export const DECLINED_DRAFT_MEMBER_LINE = "You said no, so nothing was sent or saved.";

/**
 * The words of a result that a member reads. For a card outcome that is the
 * member line of the outcome (`CARD_OUTCOME_MEMBER_LINES`), then the act
 * sentence that the server put between what happened and the next step
 * ("No lead was created for Veena."). It never holds the model's text: not
 * "the member", and not the next step.
 *
 * A text that does not start with a head of the table is not a card outcome:
 * it comes back as it was, a stored result of before HRD-7 too. A head with
 * a next step of its own (the email redraft texts) gives the member line
 * alone, because its act cannot be told from its steps.
 */
export function memberLineOf(text: string | null | undefined): string {
  const raw = text ?? "";
  const t = raw.trim();
  const outcome = cardOutcomeOf(t);
  if (outcome === null) return raw;
  // Task 3978: a decline whose draft the member asked to delete has words of its own.
  const draft = outcome === "declined" && t.startsWith(`${DECLINED_DRAFT.lead}: ${DECLINED_DRAFT.happened}`);
  const row = draft ? DECLINED_DRAFT : CARD_OUTCOME_TEXTS[outcome];
  const head = `${row.lead}: ${row.happened}`;
  if (!t.startsWith(head)) return raw;
  const line = draft ? DECLINED_DRAFT_MEMBER_LINE : CARD_OUTCOME_MEMBER_LINES[outcome];
  const at = t.indexOf(row.next, head.length);
  const act = at >= 0 ? t.slice(head.length, at).trim() : "";
  return act ? `${line} ${act}` : line;
}

/**
 * The outcomes of a card that did nothing and was no message of the member:
 * a no, a timeout, no card, another member's answer, a change since. The
 * receipt draws each one as "Cancelled", as it drew the one text of before
 * (D200: the look does not change). Two outcomes are not in it. A card that
 * the member's own chat message closed is no decline, and each card file
 * keeps its own receipt for it. A parked card still waits for the member, so
 * it is never "Cancelled".
 */
export const NOT_DONE_AT_CARD: ReadonlySet<CardOutcome> = new Set<CardOutcome>([
  "declined",
  "timed out",
  "no card",
  "another member answered",
  "changed since",
]);
