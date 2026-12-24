/**
 * The gray suggestion inside the chat box (task 4419, owner 2026-11-30).
 *
 * While the box is empty it shows ONE suggestion as gray text. After an answer
 * it is the top follow-up that the model wrote. In an empty chat, or under the
 * day's brief, it is the first starter pill. No suggestion means the usual
 * placeholder. Tab puts the suggestion in the box and never sends it. A phone
 * has no Tab key, so a small chip does the same.
 *
 * The rules here are pure. `components/AgentChat.tsx` holds the one box, and
 * `chatGhost.test.ts` fences each rule. The follow-up request is
 * `lib/chatFollowUps.ts`.
 */

/** One suggestion, and the key that says which answer or empty chat it is for. */
export interface Ghost {
  text: string;
  key: string;
}

/** What the chat knows when it picks the suggestion. */
export interface GhostInput {
  /** The chat that owns the box, so a hide in one chat never hides another. */
  scope: string;
  /** True while a run, a history load, an update notice or a cut answer owns the box. */
  busy: boolean;
  /** An empty chat, or a chat that holds only the day's brief. */
  starting: boolean;
  /** The first starter pill's message, if any. */
  starter: string | undefined;
  /** The id of the last answer, once it is complete and may carry follow-ups. */
  answerId: string | undefined;
  /** The follow-ups that the model wrote, with the answer that they answer. */
  followUps: { id: string; items: string[] } | null;
}

const one = (s: string | undefined): string => (s ?? "").replace(/\s+/g, " ").trim();

/** The one suggestion that the box may show now, or null for the placeholder. */
export function ghostSuggestion(a: GhostInput): Ghost | null {
  if (a.busy) return null;
  if (a.starting) {
    const text = one(a.starter);
    return text ? { text, key: `${a.scope}|starter|${text}` } : null;
  }
  if (!a.answerId || a.followUps?.id !== a.answerId) return null;
  const text = one(a.followUps.items[0]);
  return text ? { text, key: `${a.scope}|${a.answerId}|${text}` } : null;
}

/** Whether the gray text shows: the box is empty and the member did not hide it. */
export function ghostShown(ghost: Ghost | null, input: string, hiddenKey: string): Ghost | null {
  return ghost && input === "" && hiddenKey !== ghost.key ? ghost : null;
}

/** The key facts that the rule reads. */
export interface GhostKeyEvent {
  key: string;
  shiftKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  isComposing?: boolean;
}

/**
 * What a key does to the gray text. Tab accepts it, but only while it shows,
 * and never with Shift or a modifier, so a keyboard member can always leave
 * the box. Esc and a typed character hide it. Any other key does nothing.
 */
export function ghostKey(e: GhostKeyEvent, shown: boolean): "accept" | "hide" | null {
  if (!shown || e.isComposing) return null;
  if (e.key === "Tab") return e.shiftKey || e.ctrlKey || e.metaKey || e.altKey ? null : "accept";
  if (e.key === "Escape") return "hide";
  if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) return "hide";
  return null;
}

/** The line that a screen reader reads for the box. */
export function ghostDescription(text: string): string {
  return `Suggestion: ${text}. Press Tab to use it.`;
}
