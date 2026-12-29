/**
 * The sort card, pure half (WS-64 PF-4, `one_projects_app.md` §9f.7).
 *
 * To sort shows one task at a time, with one sentence and one main button.
 * This module holds which task the card shows, what the sentence and the main
 * button are, and what one Ctrl+Z takes back. `SortCard.tsx` draws it.
 *
 * Fence: `sortCard.test.ts`.
 */

import type { CaptureLineState, GuessAnswer } from "./captureLine";

// ── Which task the card shows ───────────────────────────────────────────────

/** Where the card stands: the task, and its place in the list. */
export interface CardSpot {
  id: string | null;
  index: number;
}

export const FIRST_CARD: CardSpot = { id: null, index: 0 };

/**
 * The place of the card in *ids*. A sorted task leaves the list, so the next
 * one takes its place. An Undo brings the task back, and the card shows it
 * again. After the last one, the card starts again with the skipped ones.
 */
export function cardIndex(ids: readonly string[], spot: CardSpot): number {
  const at = spot.id === null ? -1 : ids.indexOf(spot.id);
  if (at >= 0) return at;
  return spot.index < ids.length ? spot.index : 0;
}

/** The spot after "Skip" (1) or "Back" (-1). Skip goes round, and Back stops at the first card. */
export function stepCard(ids: readonly string[], index: number, by: 1 | -1): CardSpot {
  if (!ids.length) return FIRST_CARD;
  const next = by === 1 ? (index + 1) % ids.length : Math.max(0, index - 1);
  return { id: ids[next], index: next };
}

// ── The sentence and the main button ────────────────────────────────────────

/**
 * - `looking`: the guess is on its way, so no button files yet.
 * - `placed`: "Put it in Website redesign for you, no date".
 * - `mine`: the member picked My tasks.
 * - `unsure`: no project is likely enough.
 */
export type CardSays = "looking" | "placed" | "mine" | "unsure";

export function cardSays(input: { looking: boolean; line: Pick<CaptureLineState, "project">; pickedNone: boolean }): CardSays {
  if (input.line.project) return "placed";
  if (input.pickedNone) return "mine";
  return input.looking ? "looking" : "unsure";
}

/** "It mentions “pricing page”.", or null. The words come from the text of the member. */
export function whyWords(answer: GuessAnswer | null, project: string | undefined): string | null {
  const why = answer?.why;
  if (!why?.words.length || !project || answer?.strength !== "strong" || answer.project?.id !== project) return null;
  const said = `“${why.words.join(" ")}”`;
  return why.kind === "name" ? `It mentions ${said}.` : `Other tasks there mention ${said}.`;
}

// ── Undo ────────────────────────────────────────────────────────────────────

/**
 * What Ctrl+Z on the card takes back. A filing that waits is cancelled, and an
 * act that was saved is undone by the store. Only the LAST of them counts.
 * "nothing": the last act was a filing that is sent, which has no Undo (D62).
 * *actBefore* is the store's snapshot at the moment the filing started.
 */
export function undoOf(input: { act: object | null; actBefore: object | null; filed: boolean; waits: boolean }): "filing" | "act" | "nothing" {
  if (!input.filed || (input.act && input.act !== input.actBefore)) return input.act ? "act" : "nothing";
  return input.waits ? "filing" : "nothing";
}

// ── Card or list, remembered per browser ────────────────────────────────────

export type SortMode = "card" | "list";
const MODE_KEY = "cc.tasks.sortMode";
const listeners = new Set<() => void>();

export function subscribeSortMode(cb: () => void): () => void {
  listeners.add(cb);
  return () => void listeners.delete(cb);
}

export function readSortMode(): SortMode {
  try {
    return window.localStorage.getItem(MODE_KEY) === "list" ? "list" : "card";
  } catch {
    return "card";
  }
}

export function saveSortMode(mode: SortMode): void {
  try {
    window.localStorage.setItem(MODE_KEY, mode);
  } catch { /* private mode */ }
  listeners.forEach((l) => l());
}
