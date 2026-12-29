/**
 * The three first asks of a new member (WS-OB OB-10, `onboarding.md` §12.2).
 * The welcome question already says what the member does most. This table turns
 * that answer into three clicks: in the empty chat, and on My Day until the
 * member first writes to the assistant.
 *
 * Every rule here is pure. Fence: `firstAsks.test.ts`, and
 * `e2e/first-asks.spec.ts` in a browser.
 *
 * - The table is fixed. No model writes an ask (`chat_first_surface.md` CF-4).
 * - Each ask works in a new company. No ask needs a connected mailbox, a
 *   calendar or an integration, so none can end in "connect this first".
 * - An ask that reads an app names it in `app`. A member who cannot open that
 *   app gets a general ask in its place, so a click never meets a refusal.
 * - The feed wins. A card of the feed that makes a pill hides these asks.
 */
import { canSeePath, type Access } from "@/lib/access";
import { pillOfCard, STARTER_PILL_COUNT, type StarterCard, type StarterPill } from "@/lib/starterPills";

import type { PresetId } from "./presets";

export interface FirstAsk {
  /** What the pill shows: a short request in the member's voice. */
  label: string;
  /** What a click sends. */
  message: string;
  /** The app the ask reads. Absent: the ask needs no app. */
  app?: string;
}

/** The asks that need no app. They fill the place of an ask the member cannot use. */
export const GENERAL_ASKS: readonly FirstAsk[] = [
  { label: "What can you do for me?", message: "What can you do for me here? Give me three examples that I can try today." },
  { label: "Write a message with me", message: "Help me write a message. Ask me who it is for and what it must say." },
  { label: "Turn my notes into a plan", message: "Help me turn my notes into a plan. Ask me to paste the notes first." },
];

/** Three asks for each preset. The role default of "Skip for now" is a preset too. */
export const FIRST_ASKS: Readonly<Record<PresetId, readonly FirstAsk[]>> = {
  founder: [
    { label: "Plan our first project with me", message: "Help me plan our first project. Ask me what we want to get done, then suggest the tasks.", app: "/projects" },
    { label: "What can I hand over to you?", message: "I run this company. What work can you take off my hands? Give me three examples that I can try today." },
    { label: "Show me who is on my team", message: "Who is in our company here, and what does each person do?", app: "/people" },
  ],
  "sales-manager": [
    { label: "Which deals went quiet this week?", message: "Which of my deals went quiet this week? If I have no deals yet, help me add the first one.", app: "/crm" },
    { label: "Plan my customer calls", message: "Help me plan my customer calls for this week. Ask me who I must talk to and why." },
    { label: "Write a follow-up to a customer", message: "Help me write a follow-up to a customer. Ask me who it is for and what we last agreed." },
  ],
  "marketing-lead": [
    { label: "Plan a campaign with me", message: "Help me plan a campaign. Ask me about the goal and the date, then suggest the tasks.", app: "/projects" },
    { label: "Give me ten content ideas", message: "Suggest ten content ideas for our company. Ask me first what we sell and who buys it." },
    { label: "Draft a launch announcement", message: "Help me draft a launch announcement. Ask me what we launch, when, and who reads it." },
  ],
  "finance-manager": [
    { label: "Plan this month's payments", message: "Help me plan the payments of this month. Ask me what is due, to whom and when, then put it in order." },
    { label: "Make a month-end checklist", message: "Make a month-end checklist for our company. Ask me what we close each month." },
    { label: "Write a payment reminder", message: "Help me write a polite payment reminder. Ask me who it is for and which invoice it is about." },
  ],
  "operations-manager": [
    { label: "Plan a project from a goal", message: "Help me plan a project from a goal. Ask me for the goal and the date, then suggest the tasks.", app: "/projects" },
    { label: "Which work is behind?", message: "Which projects or tasks are behind? If we have none yet, help me add the first project.", app: "/projects" },
    { label: "Write a weekly status update", message: "Help me write a weekly status update. Ask me what moved, what is stuck and what comes next." },
  ],
  engineer: [
    { label: "What should I work on first?", message: "What should I work on first today? If I have no tasks yet, help me add them.", app: "/tasks" },
    { label: "Break my work into steps", message: "Help me break a piece of work into small steps. Ask me what I want to build." },
    { label: "Write an update for my team", message: "Help me write a short update for my team. Ask me what I finished and what is next." },
  ],
  "accounts-assistant": [
    { label: "What is due this week?", message: "What is due for me this week? If I have no tasks yet, help me add them.", app: "/tasks" },
    { label: "Write a payment reminder", message: "Help me write a polite payment reminder. Ask me who it is for and which invoice it is about." },
    { label: "Make a month-end checklist", message: "Make a month-end checklist for the accounts. Ask me what I close each month." },
  ],
  "new-hire": [
    { label: "What should I do first?", message: "I am new here. What should I look at first, and what can you help me with?" },
    { label: "Show me who is on my team", message: "Who is in our company here, and what does each person do?", app: "/people" },
    { label: "Show my open tasks", message: "Show my open tasks. If I have none yet, tell me how work reaches me.", app: "/tasks" },
  ],
};

/**
 * The three asks of a member: the preset's, less each one whose app the member
 * cannot open, then general asks up to three. Always three.
 */
export function firstAsksFor(preset: PresetId, access: Access): FirstAsk[] {
  const usable = FIRST_ASKS[preset].filter((a) => !a.app || canSeePath(access, a.app));
  return [...usable, ...GENERAL_ASKS].slice(0, STARTER_PILL_COUNT);
}

/**
 * What a place that wants the asks may draw.
 *
 * - `off`: the flag is off, the layout did not load, or the member was never
 *   asked. The place keeps its own list.
 * - `waiting`: a read is still out. The place draws no fixed list, because a
 *   list that changes under the cursor sends the wrong words.
 * - `ready`: the member answered the question, or skipped it.
 */
export function asksState(a: {
  on: boolean;
  accessLoading: boolean;
  shellLoading: boolean;
  shellEnabled: boolean;
  answered: "answered" | "skipped" | null | undefined;
}): "off" | "waiting" | "ready" {
  if (!a.on) return "off";
  if (a.accessLoading || a.shellLoading) return "waiting";
  return a.shellEnabled && a.answered ? "ready" : "off";
}

/** The asks as starter pills, with no app icon: they come from no card. */
export function firstAskPills(preset: PresetId, access: Access): StarterPill[] {
  return firstAsksFor(preset, access).map((a) => ({ label: a.label, message: a.message, app: null }));
}

/**
 * Whether My Day shows the asks. Every fact must be in, and say that the
 * member is new. The first message to the assistant ends them for good: the
 * server holds that mark (`chat_first_message_at`), and `hasChats` stands in
 * for a member who wrote before the mark existed.
 */
export function asksShowOnMyDay(a: {
  /** The asks are ready: the flags are on, and the member answered or skipped. */
  ready: boolean;
  /** The server's mark. `undefined` while the layout has not answered. */
  firstMessageAt: string | null | undefined;
  /** This page already knows that the member wrote. */
  retiredHere: boolean;
  /** Null until the chat list has answered. */
  hasChats: boolean | null;
  welcomeOpen: boolean;
  /** The chat is on screen. Its empty state shows the same asks, so the page must not repeat them. */
  assistantOpen: boolean;
  /** The feed's cards. `null`: the feed is off. `undefined`: it has not answered. */
  cards: readonly StarterCard[] | null | undefined;
}): boolean {
  if (!a.ready || a.welcomeOpen || a.assistantOpen || a.retiredHere) return false;
  if (a.firstMessageAt !== null || a.hasChats !== false) return false;
  if (a.cards === undefined) return false;
  return !(a.cards ?? []).some((c) => pillOfCard(c) !== null);
}
