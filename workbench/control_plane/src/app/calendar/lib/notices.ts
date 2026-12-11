/**
 * The notices above the Calendar grid (CAL-UX-3). Today six strips can stack
 * there. The page now shows ONE line: the most important notice with its one
 * button, and "N more" for the rest. This module holds the order and the
 * split, and no React, so a test can drive it.
 *
 * Fence: `notices.test.ts`.
 */

/** From the most important to the least. */
export const NOTICE_ORDER = ["invite", "overdue", "start", "connect", "note"] as const;
export type NoticeId = (typeof NOTICE_ORDER)[number];

export interface NoticeAction {
  label: string;
  onClick: () => void;
}

export interface Notice {
  id: NoticeId;
  /** The words before the bold part, or all the words. */
  text: string;
  /** The bold part, such as the title of a meeting. */
  strong?: string;
  /** The words after the bold part. */
  rest?: string;
  /** The one button. */
  action?: NoticeAction;
  /** A quiet second button, such as Skip. It shows on the line and in the panel. */
  secondary?: NoticeAction;
}

/** The most important notice, and the others in order. */
export function splitNotices(list: readonly Notice[]): { first: Notice | null; more: Notice[] } {
  const sorted = [...list].sort((a, b) => NOTICE_ORDER.indexOf(a.id) - NOTICE_ORDER.indexOf(b.id));
  return { first: sorted[0] ?? null, more: sorted.slice(1) };
}

/** The words of the button that opens the others. */
export function moreWords(n: number): string {
  return `${n} more`;
}

/** The line of one waiting invite, or of several. */
export function inviteNotice(
  invites: ReadonlyArray<{ title: string; when: string }>,
): { text: string; strong?: string; rest?: string } | null {
  if (invites.length === 0) return null;
  if (invites.length > 1) return { text: `${invites.length} new invites wait for your answer` };
  const one = invites[0];
  return { text: "New invite: ", strong: one.title, rest: `, ${one.when}` };
}

export function overdueWords(n: number): string {
  return `${n} unfinished task${n === 1 ? "" : "s"} from earlier ${n === 1 ? "is" : "are"} still on your calendar.`;
}
