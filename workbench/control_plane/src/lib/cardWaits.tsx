"use client";

/**
 * True while a card of the chat waits on the member (`cardWaits` in `AgentChat`, from
 * `askPin.pendingAsk`). The member must decide now, so a failed step reads red at once and its
 * receipt shows, although the turn still runs (task 6982, `lib/stepTone.ts`).
 */
import { createContext } from "react";

export const CardWaitsContext = createContext(false);

/** True while a failed step can still turn out well: the turn runs, and no card waits. The trail
 *  gives it to the steps of a hand-off, which draw inside a row. */
export const StepsOpenContext = createContext(false);
