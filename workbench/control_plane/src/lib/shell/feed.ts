/**
 * My Day's live feed, as the browser reads it (`my_day_feed.md` §14.1 and
 * §14.1a, WS-58 MD-1b).
 *
 * `GET /api/shell/feed` gives the ranked cards, their groups and the needs
 * view of the same provider run. This file is the ONE client of that route:
 * the shape, the cache key, the fetch, the groups and the acts a card may
 * draw. `FeedCard.tsx` only draws what it decides.
 *
 * **One provider run for each poll.** The answer carries the needs view
 * (`answer.needs`, exactly `GET /shell/needs?limit=30`). `fetchFeed` stores it
 * under the needs key when a network answer lands, so the bell and the
 * sidebar counts read it with no second request. ⚠️ Only the fetcher writes
 * it, through `guardedPut`. An effect on the feed's data would also run for a
 * cached feed of any age, and it would replace a newer needs entry.
 *
 * **The acts call the OWNING app's code**, as NS-3 does. A `tap` act becomes
 * a needs row, and `runAct` in `needs.ts` runs it. An `open` act is a link.
 * A way this client does not know draws nothing.
 *
 * **The life of a card** (WS-58 MD-2b, §6). The card keeps the five state
 * fields of MD-2a, so it draws a dot for `new`, "Updated" and "Still open".
 * A source that failed keeps its cards from its last `ok` answer, for 5
 * minutes at most (`carryCards`, §6.1). The order holds during a visit
 * (`columnView`, §7 rule 4). `feedState.ts` writes the state.
 *
 * **Handled** (WS-58 MD-2c, §6.7). The answer carries `handled`, what the
 * apps closed for the member today, and `handled_ok`. Neither is a card, so
 * neither enters the cut, the pill or the visit. With the feed on, the
 * summary counts the feed's open cards of Now and Needs you
 * (`feedNeedsCount`), and "The rest is handled." needs `handledClaim`.
 *
 * **Why am I seeing this** (LOOP-4b, `proactive_loop.md` §7.2 W4). A card of
 * an org that learns carries `why_seen`, and `readCard` keeps its strings.
 * When the visit holds a card in another group, `visitCards` drops the first
 * sentence, because that sentence names the group.
 *
 * Fence: `feed.test.ts`, `feedState.test.ts` and `feedHandled.test.ts`.
 */
import { PROJECTS_CACHE } from "@/app/projects/lib/api";
import { fmtClock } from "@/app/tasks/lib/utils";
import { cacheKey, guardedPut, onClear } from "@/lib/dataCache";
import { isInAppPath } from "@/lib/inAppLink";
import { NAV_SECTIONS } from "@/lib/nav";

import { APP_NAMES, type FailedSource, appIcon, failedLines, isFailedSource } from "./myDay";
import { isReminderKind } from "./reminderKinds";
import {
  KIND_ORDER,
  type NeedsApp,
  type NeedsFeed,
  type NeedsItem,
  type NeedsKind,
  type NeedsSource,
  type SourceState,
  NEEDS_APP_HREF,
  needsKey,
  readFeed,
} from "./needs";
import { readChatAsk } from "./chatAsk";
import { shellChatOn } from "./chatFlag";
import { ACT_HOLD_MS } from "./needsActs";
import { productName } from "@/lib/brand";

// ── The shape (§14.1a) ──────────────────────────────────────────────────────

/**
 * The app ids of the feed apps that had no needs source, and the pane each
 * one opens. CRM-FORMS S8 gave `crm` a needs source too (`crm_forms`), and the
 * feed-only `crm` source keeps its line here. `calendar` came with MD-1. `crm`, `people` and `chat` come with
 * MD-3b (§5.8 item 6), before any of their kinds. `knowledge` comes with
 * WS-61 KB-9a (`knowledge_base.md` §9), and `organization` with ORG-USAGE-4a. A card's icon is the icon of this
 * pane in the manifest (`feedAppIcon`).
 */
const FEED_ONLY_APP_HREF = {
  calendar: "/calendar",
  crm: "/crm",
  people: "/people",
  chat: "/chat",
  knowledge: "/knowledge",
  // ORG-USAGE-4a: the weekly usage card of an admin opens Organisation.
  organization: "/settings/organization",
} as const;

/** The app ids of the feed: the needs apps, and the feed-only apps above. */
export type FeedApp = NeedsApp | keyof typeof FEED_ONLY_APP_HREF;

/** The group ids, in their one order. MD-1 emits the first four. */
export const GROUP_ORDER = ["now", "needs_you", "ready", "fyi", "later", "handled"] as const;
export type FeedGroupId = (typeof GROUP_ORDER)[number];

export const GROUP_LABELS: Readonly<Record<FeedGroupId, string>> = {
  now: "Now",
  needs_you: "Needs you",
  ready: "Ready for you",
  fyi: "For your information",
  later: "Later",
  handled: "Handled today",
};

export type FeedWay = "tap" | "expand" | "open";

export interface FeedAct {
  id: string;
  label: string;
  class?: string;
  way: FeedWay;
  /** A `tap` act: the needs act it runs, `done` or `read`. */
  act?: string | null;
  /** The first ref. For a merged `read` act it is the first of `act_refs`. */
  act_ref?: string | null;
  /**
   * A `read` act: every unread notification id on the task, newest first
   * (§14.1a, MD-1a repair round 1). Absent, the act reads as `[act_ref]`.
   */
  act_refs?: string[] | null;
  /** An `open` act: where it goes. */
  href?: string | null;
}

export interface FeedCard {
  signal_id: string;
  app: FeedApp;
  /**
   * The source of the card's main signal, when it is not `app` (MD-3c,
   * §5.9 item 1, §14.1a). The source `tasks_followups` gives cards of the
   * `tasks` app, so the carry of a failed source keys on this. Absent, the
   * source is the app, as for every source before MD-3c.
   */
  source?: string;
  kind: string;
  folded: string[];
  group: FeedGroupId;
  score: number | null;
  title: string;
  why: string | null;
  at: string | null;
  /** The door to the entity: a path of this app, or "" for none (MD-2c fix round 1). */
  href: string;
  acts: FeedAct[];
  // The state fields of MD-2a (`my_day_feed.md` §14.1a, §6.8). Optional: an
  // older gateway sends none. MD-2b draws the dot, "Updated" and "Still open".
  /** `new`, `seen` or `later`. */
  state?: "new" | "seen" | "later";
  /** The card came back because its own facts changed (§6.3 rule 3). */
  updated?: boolean;
  /** A seen card that turned urgent since the member saw it (§6.3 rule 4). */
  still_open?: boolean;
  /** The visits of the member's day. */
  visits?: number;
  /** The state fingerprint that `POST /api/shell/feed/state` sends back (§6.8 item 1). */
  state_fp?: string;
  /**
   * "Why am I seeing this" (LOOP-4b, `proactive_loop.md` §7.2 W1 and W4): the
   * server's sentences about this card, and the first one names its group. Only
   * an org that learns gets it. Absent, the card has no such menu item.
   */
  why_seen?: string[];
  /**
   * PW-1 (`proactive_agent.md` §13.6). The start of the follow-up draft of a
   * `no_answer` thread, read only (`facts.draft`). The card draws it with
   * `DraftPreview`, and its one act opens the draft. Absent: no draft.
   */
  draft?: string;
  /**
   * WAIT-2 (`chatAsk.ts`): the question of a waiting chat, which a model wrote,
   * and the name of the chat. Draw the question with `cardTitle` only.
   */
  ask?: string;
  chat?: string;
  /** NDG-4 (`itemChat.ts`): the card has the act "Open chat". Sent only while `ITEM_CHAT_ORGS` holds the org. */
  openChat?: true;
  /** NDG-4: the id of the first message of the item's chat, so that chat finds its card. */
  chatRow?: string;
}

/**
 * PW-1 (`proactive_agent.md` §13.6, Metorite task 5787). The kind of the one
 * offer "Draft follow-ups for me", and the act of its tap. The tap runs the
 * email app's own settings write (`followUpOffer.ts`), never a needs act. The
 * gateway sends the same two names (`feed.py`).
 */
export const FOLLOW_UP_OFFER_KIND = "followup_offer";
export const FOLLOW_UP_OFFER_ACT = "follow_up_drafts";

/** True for the card of the offer. Its why line states the cost, so the card draws it in full. */
export const isOfferCard = (card: Pick<FeedCard, "kind">): boolean => card.kind === FOLLOW_UP_OFFER_KIND;

/** True for the tap of the offer: it names its mailbox in `act_ref`. */
export const isOfferAct = (act: Pick<FeedAct, "way" | "act" | "act_ref">): boolean =>
  act.way === "tap" && act.act === FOLLOW_UP_OFFER_ACT && !!act.act_ref;

/**
 * NDG-2 (`proactive_reach.md` §19.2, Metorite task 7004). The kind of a chat
 * question that got too old to answer, and the act of its tap. The tap opens
 * the chat and sends one fixed message (`feedAskAgain.ts`). It is no needs act,
 * and no route runs it. The gateway sends the same two names (`feed.py`).
 */
export const ASK_EXPIRED_KIND = "agent_ask_expired";
export const ASK_AGAIN_ACT = "ask_again";

/** True for the card of a question that got too old. No run waits on it. */
export const isAskExpiredCard = (card: Pick<FeedCard, "kind">): boolean => card.kind === ASK_EXPIRED_KIND;

/** True for the tap "Ask again": it names its chat in `act_ref`. */
export const isAskAgainAct = (act: Pick<FeedAct, "way" | "act" | "act_ref">): boolean =>
  act.way === "tap" && act.act === ASK_AGAIN_ACT && !!act.act_ref;

/**
 * The card of the agent questions that wait on the member (WS-55 EA-18c,
 * `external_agent_access.md` §12.8). ONE card, keyed `questions:mine`. The
 * gateway writes its why line (project path, the oldest question, its options,
 * and how many more wait) and its one `answer` act, a link to the list in
 * Projects (`?app=questions`). The answer runs the list's own write (D100,
 * D101), so this file draws no answer and keeps no copy of the rules. `AiWaitingCard`
 * is the chat's card, and it is not this one.
 */
export const AGENT_QUESTIONS_KIND = "agent_questions";
export const AGENT_QUESTIONS_SIGNAL = "questions:mine";
export const AGENT_QUESTIONS_HREF = "/projects?app=questions";

/**
 * EA-18e (task 2964, D100, D101). The one act that opens inside its card on
 * My Day: the `answer` act of the agent-questions card. The gateway still sends
 * it as a link (`open`, to `AGENT_QUESTIONS_HREF`), so an old client and the
 * door stay as they were. The column draws it as an `expand` act: the list of
 * questions opens under the card, and the answer runs the Questions list's own
 * write. Pure, so a test fences it.
 */
export const isExpandAct = (card: Pick<FeedCard, "kind">, act: Pick<FeedAct, "id" | "way">): boolean =>
  card.kind === AGENT_QUESTIONS_KIND && act.id === "answer" && act.way === "open";

/** True for the card of the agent questions. */
export const isAgentQuestionsCard = (card: Pick<FeedCard, "kind">): boolean =>
  card.kind === AGENT_QUESTIONS_KIND;

/** Who closed a Handled entry: the `by` table of the MD-2c ticket (§16). */
export type HandledByKind = "you" | "person" | "agent" | "system" | "rules";

export interface HandledBy {
  kind: HandledByKind;
  /** A colleague's local part or an agent's name. Null for the other kinds. */
  name: string | null;
}

/** One thing an app closed for the member since the start of the day (§6.7, §14.1a). */
export interface HandledEntry {
  app: string;
  title: string;
  href: string;
  by: HandledBy;
  at: string | null;
}

/**
 * One scheduled reminder of the rest of the member's day (RX-3). It is never
 * a card, a needs row or a count: the Reminders band draws it as a quiet row.
 */
export interface AheadReminder {
  id: string;
  title: string;
  kind: "action" | "notice";
  /** ISO with an offset. */
  fire_at: string;
  important: boolean;
}

/** The object a reminder is linked to. `label` is null when the member may not see it. */
export interface ReminderSubject {
  kind: string;
  label: string | null;
}

export interface FeedAnswer {
  cards: FeedCard[];
  /** The groups that hold a card, in the server's order. */
  groups: { id: FeedGroupId; count: number }[];
  /**
   * What the apps closed for the member today, the newest first (MD-2c). It
   * is never a card: it stays out of `cards`, the cut, the pill and the
   * visit. An older gateway sends none, and it reads as empty.
   */
  handled: HandledEntry[];
  /**
   * True when no Handled read that ran failed. An older gateway sends none,
   * and it reads as false, so the summary makes no claim.
   */
  handled_ok: boolean;
  /**
   * The scheduled reminders of the rest of the member's day, soonest first
   * (RX-3). An older gateway sends none, and it reads as empty.
   */
  reminders_ahead: AheadReminder[];
  /** The linked object of each reminder on the band, by reminder id (RX-3). */
  reminder_subjects: Record<string, ReminderSubject>;
  /**
   * The chats whose question still waits, and whose card the member's own
   * snooze or dismiss hides now (WAIT-1a), as `chat:<thread>` ids. Its one
   * reader is `aiRowsBeside`. An older gateway sends none, and it reads as
   * empty, so no row hides.
   */
  hidden_chats?: readonly string[];
  /** The needs view of the same run, or null from a gateway that sent none. */
  needs: NeedsFeed | null;
  /** Keyed by SOURCE id, as the server sends it: `reminders` is a source, not an app. */
  sources: Partial<Record<FeedApp | NeedsSource, SourceState>>;
  /**
   * The app of each source, by source id (MD-3b, §14.1a). An MD-3 source has
   * an id of its own, such as `crm_followups`, so the client maps a failed or
   * capped source to its app through this. A source with no entry is its own
   * app, so an answer from an older gateway reads as before.
   */
  source_apps?: Readonly<Record<string, string>>;
  capped: FeedApp[];
  /**
   * When `fetchFeed` sent the request, in ms. The overlay of the feed's own
   * acts compares it with the time of each act (`feedHiddenRows`). An answer
   * that no fetch stamped reads as 0, older than any act.
   */
  fetchedAt: number;
}

// ── The cache key and the fetch ─────────────────────────────────────────────

/** The cards the page asks for: the route's default (§14.1a). */
export const FEED_LIMIT = 40;

/** The cards shown at once. The member asks for the next 20 (§14.1). */
export const FEED_SHOWN = 20;

/**
 * The key lives in the Projects family ON PURPOSE, as `NEEDS_CACHE` does.
 * Each Projects write drops that family, so a Done drops the feed and the
 * needs view together, and both read again.
 */
export const FEED_CACHE = `${PROJECTS_CACHE}shell/feed`;

export const feedKey = (limit = FEED_LIMIT): string => cacheKey(FEED_CACHE, { limit });

const isGroup = (v: unknown): v is FeedGroupId =>
  typeof v === "string" && (GROUP_ORDER as readonly string[]).includes(v);

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);

/** The link, only when it is a path of this app (`isInAppPath`), else null (MD-2c fix round 1). */
const inApp = (v: unknown): string | null => (typeof v === "string" && isInAppPath(v) ? v : null);

/**
 * One act, or null. An `open` act whose link is not a path of this app is
 * dropped, so a card never opens another site or runs a script.
 */
function readAct(raw: unknown): FeedAct | null {
  const a = raw as Partial<FeedAct> | null;
  if (!a || typeof a !== "object" || typeof a.label !== "string") return null;
  if (a.way !== "tap" && a.way !== "expand" && a.way !== "open") return null;
  const href = inApp(a.href);
  if (a.way === "open" && href === null) return null;
  return {
    id: typeof a.id === "string" ? a.id : a.label,
    label: a.label,
    class: str(a.class) ?? undefined,
    way: a.way,
    act: str(a.act),
    act_ref: str(a.act_ref),
    act_refs: Array.isArray(a.act_refs) ? a.act_refs.filter((r): r is string => typeof r === "string" && !!r) : null,
    href,
  };
}

/** The three states a shown card can have (§14.1a). */
const CARD_STATES = new Set(["new", "seen", "later"]);

/** The patterns of the gateway's POST contract (§6.8). */
export const STATE_FP = /^[0-9a-f]{8,64}$/;
/** The id of the first message of the chat of an item (`item_chat.item_message_id`). */
export const ITEM_ROW = /^item-[0-9a-f]{32}$/;
export const SIGNAL_ID = /^[a-z_]+:[^\s]{1,200}$/;

/**
 * The state fields of a card, only when each is well formed (MD-2b). A
 * `state_fp` outside the gateway's pattern is dropped, because one bad item
 * makes the gateway refuse the whole batch with 422.
 */
function readState(c: Record<string, unknown>): Partial<FeedCard> {
  const out: Partial<FeedCard> = {};
  if (typeof c.state === "string" && CARD_STATES.has(c.state)) out.state = c.state as FeedCard["state"];
  if (c.updated === true) out.updated = true;
  if (c.still_open === true) out.still_open = true;
  if (typeof c.visits === "number" && Number.isFinite(c.visits)) out.visits = c.visits;
  if (typeof c.state_fp === "string" && STATE_FP.test(c.state_fp)) out.state_fp = c.state_fp;
  return out;
}

/**
 * Whether the client may write state for this card: it has a `state_fp`, and
 * its id and fingerprint pass the gateway's patterns. A card that may not
 * gets no menu, and the seen observer never sends it.
 */
export function sendable(card: Pick<FeedCard, "signal_id" | "state_fp">): boolean {
  return !!card.state_fp && STATE_FP.test(card.state_fp) && SIGNAL_ID.test(card.signal_id);
}

/** The sentences of `why_seen` (LOOP-4b): the strings only, and no key for an empty list. */
function readWhy(raw: unknown): Pick<FeedCard, "why_seen"> {
  const lines = Array.isArray(raw) ? raw.filter((l): l is string => typeof l === "string" && !!l) : [];
  return lines.length > 0 ? { why_seen: lines } : {};
}

function readCard(raw: unknown): FeedCard | null {
  const c = raw as Record<string, unknown> | null;
  if (!c || typeof c !== "object") return null;
  if (typeof c.signal_id !== "string" || typeof c.title !== "string" || typeof c.href !== "string") return null;
  if (typeof c.app !== "string" || typeof c.kind !== "string" || !isGroup(c.group)) return null;
  // Handled is never a card (MD-2c): it stays out of the cut and the pill.
  if (c.group === "handled") return null;
  return {
    signal_id: c.signal_id,
    app: c.app as FeedApp,
    ...(typeof c.source === "string" && c.source ? { source: c.source } : {}),
    kind: c.kind,
    folded: Array.isArray(c.folded) ? c.folded.filter((k): k is string => typeof k === "string") : [],
    group: c.group,
    score: typeof c.score === "number" ? c.score : null,
    title: c.title,
    why: str(c.why),
    at: str(c.at),
    // A link that is not a path of this app draws the title with no link.
    href: inApp(c.href) ?? "",
    acts: Array.isArray(c.acts) ? c.acts.map(readAct).filter((a): a is FeedAct => a !== null) : [],
    ...readState(c),
    ...readWhy(c.why_seen),
    ...readDraft(c),
    ...readDoors(c),
    ...readChatAsk(c),
  };
}

/** NDG-4: the marks of the item chat (`item_chat.with_doors`). Only the exact shapes count. */
function readDoors(c: Record<string, unknown>): Pick<FeedCard, "openChat" | "chatRow"> {
  return {
    ...(c.open_chat === true ? { openChat: true as const } : {}),
    ...(typeof c.chat_row === "string" && ITEM_ROW.test(c.chat_row) ? { chatRow: c.chat_row } : {}),
  };
}

/** PW-1: the draft of a `no_answer` card, only as a text that is not empty. */
function readDraft(c: Record<string, unknown>): Pick<FeedCard, "draft"> {
  const facts = c.facts as Record<string, unknown> | null;
  if (c.kind !== "no_answer" || !facts || typeof facts !== "object") return {};
  const draft = typeof facts.draft === "string" ? facts.draft.trim() : "";
  return draft ? { draft } : {};
}

const BY_KINDS: ReadonlySet<string> = new Set<HandledByKind>(["you", "person", "agent", "system", "rules"]);

/**
 * One Handled entry, or null when the column cannot draw it: no title, a
 * `by` of a kind this client does not know, or a link that is not a path of
 * this app. Only an in-app path is a link, so an entry never opens another
 * site or runs a script.
 */
function readHandled(raw: unknown): HandledEntry | null {
  const e = raw as Record<string, unknown> | null;
  if (!e || typeof e !== "object") return null;
  if (typeof e.app !== "string" || typeof e.title !== "string" || !e.title.trim()) return null;
  const href = inApp(e.href);
  if (href === null) return null;
  const by = e.by as Record<string, unknown> | null;
  if (!by || typeof by !== "object" || typeof by.kind !== "string" || !BY_KINDS.has(by.kind)) return null;
  return {
    app: e.app,
    title: e.title,
    href,
    by: { kind: by.kind as HandledByKind, name: typeof by.name === "string" && by.name ? by.name : null },
    at: str(e.at),
  };
}

/** The upcoming reminders of the band, each row with an id, a title and a real time. */
function readAhead(raw: unknown): AheadReminder[] {
  if (!Array.isArray(raw)) return [];
  const out: AheadReminder[] = [];
  for (const r of raw as Record<string, unknown>[]) {
    if (!r || typeof r !== "object") continue;
    if (typeof r.id !== "string" || !r.id || typeof r.title !== "string") continue;
    if (typeof r.fire_at !== "string" || Number.isNaN(Date.parse(r.fire_at))) continue;
    out.push({
      id: r.id,
      title: r.title,
      kind: r.kind === "notice" ? "notice" : "action",
      fire_at: r.fire_at,
      important: r.important === true,
    });
  }
  return out;
}

/** The `reminder_subjects` map, with each entry that is not well formed dropped. */
function readSubjects(raw: unknown): Record<string, ReminderSubject> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, ReminderSubject> = {};
  for (const [id, v] of Object.entries(raw as Record<string, unknown>)) {
    const e = v as Record<string, unknown> | null;
    if (!e || typeof e !== "object" || typeof e.kind !== "string" || !e.kind) continue;
    out[id] = { kind: e.kind, label: typeof e.label === "string" && e.label ? e.label : null };
  }
  return out;
}

/** The `hidden_chats` ids, with each entry that names no chat dropped. */
function readHiddenChats(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter((id): id is string => typeof id === "string" && id.startsWith("chat:") && id.length > "chat:".length);
}

/** The `source_apps` map, with each entry that is not text dropped. */
function readSourceApps(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, string> = {};
  for (const [source, app] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof app === "string" && app) out[source] = app;
  }
  return out;
}

/**
 * The app of a source (MD-3b, §14.1a). A source that the map does not name
 * is its own app, as every source was before MD-3b.
 */
export function sourceApp(sourceApps: Readonly<Record<string, string>> | undefined, source: string): string {
  return sourceApps && Object.hasOwn(sourceApps, source) ? sourceApps[source] : source;
}

/**
 * Read an answer defensively. A field the server left out reads as empty, and
 * a card with no id, title, link or known group is dropped, so the column
 * never throws on a gateway older or newer than this client.
 */
export function readFeedAnswer(raw: unknown): FeedAnswer {
  const body = (raw ?? {}) as Record<string, unknown>;
  const cards = Array.isArray(body.cards) ? body.cards.map(readCard).filter((c): c is FeedCard => c !== null) : [];
  const groups = Array.isArray(body.groups)
    ? body.groups
        .filter((g): g is { id: FeedGroupId; count: unknown } => !!g && isGroup((g as { id?: unknown }).id))
        .filter((g) => g.id !== "handled")
        .map((g) => ({ id: g.id, count: typeof g.count === "number" ? g.count : 0 }))
    : [];
  const handled = Array.isArray(body.handled)
    ? body.handled.map(readHandled).filter((e): e is HandledEntry => e !== null)
    : [];
  return {
    cards,
    groups,
    handled,
    handled_ok: Array.isArray(body.handled) && body.handled_ok === true,
    reminders_ahead: readAhead(body.reminders_ahead),
    reminder_subjects: readSubjects(body.reminder_subjects),
    hidden_chats: readHiddenChats(body.hidden_chats),
    needs: body.needs && typeof body.needs === "object" ? readFeed(body.needs) : null,
    sources: body.sources && typeof body.sources === "object" ? (body.sources as FeedAnswer["sources"]) : {},
    source_apps: readSourceApps(body.source_apps),
    capped: Array.isArray(body.capped) ? (body.capped as FeedApp[]) : [],
    fetchedAt: 0,
  };
}

/**
 * Fetch the feed. A refusal or an outage throws, so the column can say so.
 *
 * When the answer lands, its needs view goes into the needs key, through
 * `guardedPut`: a write that landed during this request, or a needs answer
 * newer than it, keeps the needs entry as it is.
 *
 * The cards of a source that failed come from the last answer in which it
 * read `ok`, for 5 minutes at most (`carryCards`, §6.1).
 *
 * The gateway's read cache (MD-5a, §8.4 item 5) tags each answer. The next
 * fetch sends the tag, and a 304 keeps the answer this client holds. It still
 * stamps a new `fetchedAt` and writes the needs view again, so a 304 is a
 * fresh answer for every reader.
 */
export async function fetchFeed(limit = FEED_LIMIT): Promise<FeedAnswer> {
  const putNeeds = guardedPut<NeedsFeed>(feedKey(limit), needsKey());
  // Stamped BEFORE the request: an act after this moment is newer than
  // everything this answer can know.
  const fetchedAt = Date.now();
  const held = lastTagged.get(limit);
  const res = await fetch(`/api/shell/feed?limit=${limit}`, {
    cache: "no-store",
    // The tag of the answer this client holds (§8.4 item 5, MD-5a).
    ...(held ? { headers: { "If-None-Match": held.tag } } : {}),
  });
  let answer: FeedAnswer;
  if (res.status === 304 && held) {
    // The server's answer is the one we hold. It counts as a new answer: a
    // new `fetchedAt`, and the needs view goes into the needs key again.
    answer = held.answer;
  } else {
    if (!res.ok) throw new Error("Your feed could not load.");
    answer = readFeedAnswer(await res.json());
    const tag = res.headers.get("ETag");
    if (tag) lastTagged.set(limit, { tag, answer });
    else lastTagged.delete(limit);
  }
  if (answer.needs) putNeeds(answer.needs);
  // A card that a sound answer from after the menu act holds again is back
  // for real, for example after a snooze ended: the carry may keep it again.
  for (const c of answer.cards) {
    const at = noCarry.get(c.signal_id);
    if (at !== undefined && fetchedAt > at) noCarry.delete(c.signal_id);
  }
  const before = lastOk.get(limit) ?? new Map<string, OkCards>();
  const carried = carryCards(before, { ...answer, fetchedAt }, noCarry);
  lastOk.set(limit, noteOk(before, answer, fetchedAt));
  return carried;
}

// ── The member's feed prefs: the ONE client (WS-66 RE-9a) ───────────────────

/** The stored prefs: `user_settings.my_day_prefs`, as the gateway returns it. */
export type FeedPrefs = Readonly<Record<string, unknown>>;

const PREFS_URL = "/api/shell/feed/prefs";

/**
 * Read the member's prefs. `null` means the read failed, so a caller draws no
 * guess. A key the member never set is absent from the object. The body names
 * no member and no tenant, because the gateway takes both from the session.
 */
export async function loadFeedPrefs(): Promise<FeedPrefs | null> {
  try {
    const res = await fetch(PREFS_URL, { cache: "no-store" });
    if (!res.ok) return null;
    const data: unknown = await res.json();
    return data && typeof data === "object" ? (data as FeedPrefs) : null;
  } catch {
    return null;
  }
}

/**
 * Save one pref, and return all the prefs the server stored. `null` means the
 * save failed, and the caller keeps the old value.
 */
export async function saveFeedPref(key: string, value: unknown): Promise<FeedPrefs | null> {
  return putPrefs({ key, value });
}

/**
 * Save one change of one item of the `setup` pref (SH-12a). The server merges
 * it, so a save of this tab never replaces a choice of another tab.
 */
export async function saveSetupChange(change: unknown): Promise<FeedPrefs | null> {
  return putPrefs({ key: "setup", change });
}

async function putPrefs(body: unknown): Promise<FeedPrefs | null> {
  try {
    const res = await fetch(PREFS_URL, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) return null;
    const data: unknown = await res.json();
    return data && typeof data === "object" ? (data as FeedPrefs) : null;
  } catch {
    return null;
  }
}

// ── A failed source keeps its cards for a while (§6.1, MD-2b) ───────────────

/** How long a failed source keeps the cards of its last `ok` answer (§6.1). */
export const CARRY_MS = 5 * 60_000;

/** The cards of one source in the last RAW answer in which it read `ok`. */
export interface OkCards {
  cards: readonly FeedCard[];
  /** When that answer was fetched. The carry ends `CARRY_MS` after it. */
  at: number;
}

/**
 * The last `ok` cards of each source, for each limit. It is not the cache
 * entry, because a Projects write drops that entry, and the read after a Done
 * must still carry a failed source. It holds RAW answers only, never a
 * carried card, so a carry can never restart its own clock. Nothing reads it
 * as an answer. Memory only, and a new member starts with none.
 */
const lastOk = new Map<number, ReadonlyMap<string, OkCards>>();

/**
 * The last RAW answer and its `ETag`, for each limit (MD-5a, §8.4 item 5).
 * `fetchFeed` sends the tag as `If-None-Match`, and a 304 stands for this
 * answer. It is not the cache entry, because a Projects write drops that
 * entry, and the read after it may still get a 304. Memory only, and a new
 * member starts with none.
 */
const lastTagged = new Map<number, { tag: string; answer: FeedAnswer }>();

/**
 * Record the cards of each source that read `ok` in this raw answer. A card
 * belongs to the source of its main signal: `source`, or else its app (MD-3c,
 * §5.9 item 1). So `tasks_followups` keeps its own cards, and never a card
 * of the `tasks` source, although both give cards of the `tasks` app.
 */
export function noteOk(
  before: ReadonlyMap<string, OkCards>,
  raw: Pick<FeedAnswer, "cards" | "sources">,
  fetchedAt: number,
): ReadonlyMap<string, OkCards> {
  const next = new Map(before);
  for (const [source, state] of Object.entries(raw.sources)) {
    if (state === "ok") {
      next.set(source, { cards: raw.cards.filter((c) => (c.source ?? c.app) === source), at: fetchedAt });
    } else if (state !== "failed") next.delete(source);
  }
  return next;
}

/**
 * The cards that the member closed, with the time the write landed: a menu
 * act (`feedState.ts`), or a tap act that takes the whole card away
 * (`runFeedAct`, fix round 1). The carry never keeps one, so a snoozed or done
 * card cannot come back while its source fails. Undo takes the id out again,
 * and so does an answer fetched after that time that holds the card. Memory
 * only, for one member.
 */
const noCarry = new Map<string, number>();

/**
 * Stop the carry of this card. An act calls it before its write, with no
 * time, and again with the time its write landed.
 */
export function forgetCarry(signalId: string, at = Number.POSITIVE_INFINITY): void {
  noCarry.set(signalId, at);
}

/** Let the carry keep this card again: after a failed act, or its Undo. */
export function allowCarry(signalId: string): void {
  noCarry.delete(signalId);
}

onClear(() => {
  noCarry.clear();
  lastOk.clear();
  lastTagged.clear();
});

/**
 * Whether a source carries its cards in this answer (§6.1, decided in MD-2b
 * fix round 1). Only a source that `failed` does. A capped source does not:
 * its answer is the truth for its top 15, and the rest sit behind "Show all
 * in <app>". An absent source does not: the member no longer holds the app.
 */
export function carries(answer: Pick<FeedAnswer, "sources">, app: string): boolean {
  return answer.sources[app as FeedApp] === "failed";
}

/** The card with no `why_seen` key. The card itself does not change. */
function withoutWhy(card: FeedCard): FeedCard {
  const { why_seen, ...rest } = card;
  return why_seen ? rest : card;
}

/**
 * The answer, with the cards of each source that failed (§6.1). They come
 * from the last raw answer in which that source read `ok`, and only for
 * `CARRY_MS` after it. After that they leave, and the caveat line stays. A
 * card that `next` holds, or that `forget` holds, never comes from the carry.
 * A carried card drops `why_seen` (LOOP-4b, W4), because a time or visit
 * sentence of an older answer can be false now. Calendar is a source too. The
 * kept cards follow the new ones, and `groups` counts them.
 */
export function carryCards(
  lastOkCards: ReadonlyMap<string, OkCards>,
  next: FeedAnswer,
  forget: { has(signalId: string): boolean } = new Set<string>(),
): FeedAnswer {
  const have = new Set(next.cards.map((c) => c.signal_id));
  const kept: FeedCard[] = [];
  for (const [app, ok] of lastOkCards) {
    if (!carries(next, app) || next.fetchedAt - ok.at > CARRY_MS) continue;
    for (const c of ok.cards) {
      if (!have.has(c.signal_id) && !forget.has(c.signal_id)) kept.push(withoutWhy(c));
    }
  }
  if (kept.length === 0) return next;
  const cards = [...next.cards, ...kept];
  const order: FeedGroupId[] = next.groups.map((g) => g.id);
  for (const id of GROUP_ORDER) if (!order.includes(id) && cards.some((c) => c.group === id)) order.push(id);
  const groups = order
    .map((id) => ({ id, count: cards.filter((c) => c.group === id).length }))
    .filter((g) => g.count > 0);
  return { ...next, cards, groups };
}

// ── The order holds during a visit (§7 rule 4, MD-2b) ───────────────────────

/**
 * The place of each card at the start of a visit. A visit is the life of one
 * mounted feed column. It ends at a click on the "N new" pill, or at a
 * remount.
 */
export interface Visit {
  readonly place: ReadonlyMap<string, { index: number; group: FeedGroupId }>;
}

/** A new visit, in the order and the groups of these cards. */
export function startVisit(cards: readonly FeedCard[]): Visit {
  const place = new Map<string, { index: number; group: FeedGroupId }>();
  cards.forEach((c, index) => {
    if (!place.has(c.signal_id)) place.set(c.signal_id, { index, group: c.group });
  });
  return { place };
}

/**
 * A card that the visit draws in `group`, not in the group of the answer. The
 * first sentence of `why_seen` names the group of the answer, so it goes
 * (LOOP-4b, W4). An empty list goes too.
 */
function holdGroup(card: FeedCard, group: FeedGroupId): FeedCard {
  const { why_seen, ...rest } = card;
  const kept = why_seen?.slice(1) ?? [];
  return kept.length > 0 ? { ...rest, group, why_seen: kept } : { ...rest, group };
}

/**
 * The cards of a new answer, as the visit draws them. A card that the visit
 * knows keeps its place and its group, and takes the new content. A card that
 * the visit does not know waits: it is `fresh`, and the pill counts it. A card
 * that left the answer goes at once.
 */
export function visitCards(visit: Visit, cards: readonly FeedCard[]): { cards: FeedCard[]; fresh: FeedCard[] } {
  const known: { card: FeedCard; index: number }[] = [];
  const fresh: FeedCard[] = [];
  const taken = new Set<string>();
  for (const card of cards) {
    if (taken.has(card.signal_id)) continue;
    taken.add(card.signal_id);
    const at = visit.place.get(card.signal_id);
    if (at) known.push({ card: at.group === card.group ? card : holdGroup(card, at.group), index: at.index });
    else fresh.push(card);
  }
  known.sort((a, b) => a.index - b.index);
  return { cards: known.map((k) => k.card), fresh };
}

/**
 * What the feed column draws, as one pure rule (MD-2b fix round 1).
 *
 *   - The visit is the one the column holds, or a new one from this answer
 *     when it holds none. The column keeps the `visit` it gets back.
 *   - The groups are the visit's cards, less the cards a menu act hid
 *     (`hidden`), cut to `shown` (`feedGroups`).
 *   - `fresh` counts the new cards that the "N new" pill would bring in: only
 *     those that the cut of a new visit draws outside Later. A new card in
 *     Later, or past the cut, is not counted.
 *
 * The pill starts a new visit: the column passes `null` once.
 */
export function columnView(
  answer: Pick<FeedAnswer, "cards" | "groups"> | undefined,
  held: Visit | null,
  opts: { shown: number; marked: ReadonlySet<string>; hidden: ReadonlySet<string> },
): { visit: Visit | null; groups: ShownGroup[]; hidden: number; fresh: number } {
  if (!answer) return { visit: held, groups: [], hidden: 0, fresh: 0 };
  // PW-1: drafted follow-ups take the first follow-up slots BEFORE the visit
  // and the cut, so no cut hides a drafted card while an undrafted one shows.
  answer = { ...answer, cards: draftsFirst(answer.cards) };
  const visit = held ?? startVisit(answer.cards);
  const live = (cards: readonly FeedCard[]) => cards.filter((c) => !opts.hidden.has(c.signal_id));
  const placed = visitCards(visit, answer.cards);
  const { groups, hidden } = feedGroups({ cards: live(placed.cards), groups: answer.groups }, opts.shown, opts.marked);
  const next = feedGroups({ cards: live(answer.cards), groups: answer.groups }, opts.shown, opts.marked);
  const drawn = new Set(
    next.groups.filter((g) => g.id !== "later").flatMap((g) => g.cards.map((c) => c.signal_id)),
  );
  const fresh = placed.fresh.filter((c) => drawn.has(c.signal_id)).length;
  return { visit, groups, hidden, fresh };
}

// ── The groups ──────────────────────────────────────────────────────────────

export interface ShownGroup {
  id: FeedGroupId;
  label: string;
  cards: FeedCard[];
}

/**
 * The groups to draw. The order of the groups is the order of `groups`, and
 * the order inside a group is the server's: the client sorts nothing again.
 * A group that holds a card and is missing from `groups` follows, in the
 * order of `GROUP_ORDER`.
 *
 * The cut runs over the whole feed in that order, then groups, so `shown`
 * means cards and not cards per group. `hidden` is what the cut held back.
 * The Later group is outside the cut: it draws folded, with all its cards
 * (MD-2b).
 *
 * `marked` is the needs rows an act took off (`needsActs.ts`). A card an act
 * closed whole leaves (`cardHidden`).
 */
export function feedGroups(
  answer: Pick<FeedAnswer, "cards" | "groups">,
  shown: number,
  marked: ReadonlySet<string> = new Set(),
): { groups: ShownGroup[]; hidden: number } {
  const cards = answer.cards.filter((c) => !cardHidden(c, marked));
  const order: FeedGroupId[] = [];
  for (const g of answer.groups) if (!order.includes(g.id)) order.push(g.id);
  for (const id of GROUP_ORDER) if (!order.includes(id) && cards.some((c) => c.group === id)) order.push(id);
  const sorted = order.flatMap((id) => (id === "later" ? [] : cards.filter((c) => c.group === id)));
  const cut = sorted.slice(0, Math.max(0, shown));
  const groups = order
    .map((id) => ({
      id,
      label: GROUP_LABELS[id],
      cards: id === "later" ? cards.filter((c) => c.group === id) : cut.filter((c) => c.group === id),
    }))
    .filter((g) => g.cards.length > 0);
  return { groups, hidden: sorted.length - cut.length };
}

/** Where "Show all in <app>" goes, for each feed app. */
const FEED_APP_HREF: Readonly<Record<FeedApp, string>> = {
  ...NEEDS_APP_HREF,
  ...FEED_ONLY_APP_HREF,
  // WS-64: the `tasks` rows count on the Projects row (`NEEDS_APP_HREF`, the
  // nav badge), but "Show all" opens My work, the landing view, `app/projects/lib/myWork.ts`.
  // OP-11 fix round, item 14: straight to the Today chip of My tasks, with
  // no alias hop through the old `my-today` id.
  tasks: "/projects?app=my-tasks&chip=today",
};

/**
 * The "Show all in <app>" links at the end of a group (§6.1, MD-2b): one for
 * each app of the group's cards that stopped at its cap. A card past the cap
 * is unknown, so the member opens the app to see the rest.
 */
export function cappedLinks(
  group: Pick<ShownGroup, "cards">,
  capped: readonly string[],
  sourceApps?: Readonly<Record<string, string>>,
): { app: FeedApp; label: string; href: string }[] {
  // `capped` names sources, and a card names its app (MD-3b).
  const cappedApps = capped.map((source) => sourceApp(sourceApps, source));
  const apps: FeedApp[] = [];
  for (const c of group.cards) {
    const app = c.app as FeedApp;
    if (cappedApps.includes(app) && Object.hasOwn(FEED_APP_HREF, app) && !apps.includes(app)) apps.push(app);
  }
  return apps.map((app) => ({ app, label: `Show all in ${FEED_APP_NAMES[app]}`, href: FEED_APP_HREF[app] }));
}

// ── The acts ────────────────────────────────────────────────────────────────

const TAP_ACTS = new Set(["done", "read"]);

/**
 * The acts a card draws, in the server's order. A `tap` act needs its needs
 * act and its ref, and an `open` act needs its link. An `expand` act waits
 * for MD-8, and an act this client does not know draws nothing. "Ask again"
 * needs the one assistant, because the shell's chat sends its message.
 */
export function drawnActs(card: Pick<FeedCard, "acts">): FeedAct[] {
  return card.acts.filter((a) =>
    a.way === "tap"
      ? isOfferAct(a) || (isAskAgainAct(a) && shellChatOn()) || (!!a.act && TAP_ACTS.has(a.act) && actRows(a).length > 0)
      : a.way === "open"
        ? !!a.href
        : false,
  );
}

/** The icon of a `tap` act. */
export function tapIcon(act: Pick<FeedAct, "act">): string {
  if (act.act === "done") return "Check";
  if (act.act === FOLLOW_UP_OFFER_ACT) return "Sparkles";
  if (act.act === ASK_AGAIN_ACT) return "RefreshCw";
  return "CheckCheck";
}

// ── PW-1: the fold of the follow-ups ────────────────────────────────────────

/** The kind that folds: a mail of mine that waits for an answer. */
export const FOLLOW_UP_KIND = "no_answer";

/**
 * The `no_answer` cards that show at once (PW-1, `proactive_agent.md` §13.6).
 * The pilot holds 403 threads that wait. The rest fold into "Show more".
 */
export const FOLLOW_UPS_SHOWN = 5;

/**
 * Keep `FOLLOW_UPS_SHOWN` `no_answer` cards, and fold the rest. A card with a
 * draft is kept first, so the fold never hides a drafted card while one with
 * no draft shows (PW-1 review). Then the order of the groups and of the
 * server (by weight) picks. The kept cards keep their places. `open` keeps
 * them all. A group that loses cards keeps its full count in `total`, so its
 * header says the truth. `at` names the group that draws "Show more". Pure,
 * so `feedFollowUps.test.ts` fences it.
 */
export function foldFollowUps<
  C extends { kind: string; draft?: string },
  G extends { id: string; cards: C[]; total?: number },
>(groups: readonly G[], open: boolean, shown: number = FOLLOW_UPS_SHOWN): { groups: G[]; folded: number; at: string | null } {
  const all = groups.flatMap((g) => g.cards.filter((c) => c.kind === FOLLOW_UP_KIND));
  const drafted = all.filter((c) => !!c.draft);
  const kept = new Set([...drafted, ...all.filter((c) => !c.draft)].slice(0, Math.max(0, shown)));
  let folded = 0;
  let at: string | null = null;
  const out = groups.map((g) => {
    const cards = g.cards.filter((c) => c.kind !== FOLLOW_UP_KIND || kept.has(c));
    if (cards.length === g.cards.length) return g;
    folded += g.cards.length - cards.length;
    at ??= g.id;
    return { ...g, cards, total: g.total ?? g.cards.length };
  });
  return open ? { groups: [...groups], folded: 0, at: null } : { groups: out, folded, at };
}

/**
 * PW-1 (live review of task 5787). Inside each group, the `no_answer` cards
 * fill the places that `no_answer` cards hold, the drafted cards first, and
 * each set in the server's order. Every other card keeps its place. So the
 * first follow-up slot of a group holds a drafted card, and a cut that keeps
 * only the first slots (`feedGroups`, `topGroups`, `foldFollowUps`) shows the
 * drafts. The scores do not change (`feed_rank.py`). Pure: the same array
 * comes back when nothing moves.
 */
export function draftsFirst<C extends { kind: string; group: string; draft?: string }>(cards: readonly C[]): C[] {
  let out: C[] | null = null;
  const groups = new Set(cards.filter((c) => c.kind === FOLLOW_UP_KIND).map((c) => c.group));
  for (const group of groups) {
    const slots: number[] = [];
    cards.forEach((c, i) => {
      if (c.kind === FOLLOW_UP_KIND && c.group === group) slots.push(i);
    });
    const now = slots.map((i) => cards[i]);
    const ranked = [...now.filter((c) => !!c.draft), ...now.filter((c) => !c.draft)];
    if (ranked.every((c, i) => c === now[i])) continue;
    out ??= [...cards];
    slots.forEach((slot, i) => {
      out![slot] = ranked[i];
    });
  }
  return out ?? (cards as C[]);
}

/** "Show more · 2 follow-ups": the words of the fold. */
export function followUpsMoreLabel(n: number): string {
  return `Show more · ${n} follow-up${n === 1 ? "" : "s"}`;
}

/** The refs of a `tap` act: `act_refs` for a merged read, else `[act_ref]`. */
export function actRefs(act: Pick<FeedAct, "act" | "act_ref" | "act_refs">): string[] {
  if (act.act === "read" && act.act_refs && act.act_refs.length > 0) return act.act_refs;
  return act.act_ref ? [act.act_ref] : [];
}

/**
 * The needs rows a `tap` act closes, in the id grammar of the gateway
 * (`routes/shell/needs.py`): a done closes `tasks:<task id>`, and a read
 * closes `projects:<notification id>` for each id in `act_refs`.
 *
 * ⚠️ These are NOT the card's id. A notification folded into a task card has
 * the card id `tasks:<task id>`, and its needs rows are
 * `projects:<notification id>` (§4.1 rule 3). Every mark keys on these rows,
 * in the one store `needsActs.ts`, so the bell, the sidebar and the feed
 * drop the same rows, and the store's 30 s hold ends each mark.
 */
export function actRows(act: Pick<FeedAct, "way" | "act" | "act_ref" | "act_refs">): string[] {
  if (act.way !== "tap") return [];
  if (act.act === "done") return act.act_ref ? [`tasks:${act.act_ref}`] : [];
  if (act.act === "read") return actRefs(act).map((id) => `projects:${id}`);
  return [];
}

/**
 * The needs row a `tap` act runs as, for `runAct`. Its id is the act's first
 * row. A read carries every id in `act_refs`, so `runAct` marks each one read.
 */
export function needsRowFor(card: FeedCard, act: FeedAct): NeedsItem | null {
  const rows = actRows(act);
  if (rows.length === 0) return null;
  const done = act.act === "done";
  const kind: NeedsKind = (KIND_ORDER as readonly string[]).includes(card.kind)
    ? (card.kind as NeedsKind)
    : done
      ? "due_today"
      : "notification";
  const refs = actRefs(act);
  return {
    id: rows[0],
    app: done ? "tasks" : "projects",
    kind,
    title: card.title,
    detail: null,
    href: card.href,
    at: card.at,
    act: done ? "done" : "read",
    act_ref: refs[0],
    ...(done ? {} : { act_refs: refs }),
  };
}

/**
 * The kinds each act closes. A done closes the task, and a block belongs to
 * its task (§4.1), so it closes the task's blocks too. A done also closes the
 * task kinds of MD-3 and `promise_due`, each of which is about the task
 * (§5.9 item 5). A read closes the task's notifications and nothing else.
 */
const CLOSES: Readonly<Record<string, ReadonlySet<string>>> = {
  done: new Set([
    "overdue",
    "due_today",
    "block_soon",
    "block_overlap",
    "waiting_quiet",
    "stale_next",
    "unblocked",
    "absent_on_due",
    "promise_due",
  ]),
  read: new Set(["notification"]),
};

/**
 * Whether a `tap` act takes its whole card away: it closes the card's kind
 * and every kind folded into it. A done on a task with an unread note keeps
 * the card, because the note still needs the member. A read on a note card
 * with a block that starts soon keeps the card, because the block is live.
 */
export function actLeavesCard(card: Pick<FeedCard, "kind" | "folded">, act: Pick<FeedAct, "act">): boolean {
  const closes = CLOSES[act.act ?? ""];
  return !!closes && closes.has(card.kind) && card.folded.every((k) => closes.has(k));
}

/** Whether every needs row of a `tap` act is marked: the act is spent. */
export function actSpent(act: FeedAct, marked: ReadonlySet<string>): boolean {
  const rows = actRows(act);
  return rows.length > 0 && rows.every((r) => marked.has(r));
}

/**
 * Whether a card leaves: its spent acts close its kind and every folded kind.
 * The marks come from the one store, so a Done in the bell hides the card
 * too. A card that comes back with a live signal keys on new rows, or on a
 * kind no spent act closes, so it shows.
 */
export function cardHidden(card: FeedCard, marked: ReadonlySet<string>): boolean {
  if (marked.size === 0) return false;
  // RX-3: a reminder card has no `tap` act. The band's Done and Snooze mark
  // its own id, so the card leaves the band, the bell and the count together.
  if (isReminderKind(card.kind) && marked.has(card.signal_id)) return true;
  const closed = new Set<string>();
  for (const act of card.acts) if (actSpent(act, marked)) for (const k of CLOSES[act.act ?? ""] ?? []) closed.add(k);
  return closed.has(card.kind) && card.folded.every((k) => closed.has(k));
}

// ── The overlay of the feed's own acts (fix round 2, F1) ────────────────────
//
// The `needsActs` marks end against the NEEDS answer, and the needs read
// answers before the feed does (4 s and no Calendar). So after a Done, a
// needs answer without the row would drop the mark while the FEED answer on
// screen still predates the Done, and the done card would come back with a
// live Done. The feed therefore keeps a short overlay of its own acts: the
// needs row ids of each act, with the time of the act. Memory only, one per
// page, and no cache.

/** Each needs row the feed's own acts took off, with the time of the act. */
export type ActOverlay = ReadonlyMap<string, number>;

/**
 * The time of a row whose write has not begun (fix round 3). A Done hides
 * its row at once, and the first Done of a page session then hydrates the
 * My Tasks store before it writes. No feed answer is the truth for a row in
 * that window, so the row waits at `PENDING` until `keep`, or until the act
 * settles. A pending row never expires: the act ends it either way.
 */
export const PENDING = Number.POSITIVE_INFINITY;

/** Add these rows at `at`, or move their time to `at`. */
export function overlayAdd(overlay: ActOverlay, rows: readonly string[], at: number): ActOverlay {
  const next = new Map(overlay);
  for (const row of rows) next.set(row, at);
  return next;
}

/** Drop these rows. The same object when none of them is there. */
export function overlayDrop(overlay: ActOverlay, rows: readonly string[]): ActOverlay {
  if (!rows.some((r) => overlay.has(r))) return overlay;
  const next = new Map(overlay);
  for (const row of rows) next.delete(row);
  return next;
}

/** The rows whose hold of `ACT_HOLD_MS` has ended at `now`. */
export function overlayExpired(overlay: ActOverlay, now: number): string[] {
  return [...overlay].filter(([, at]) => now - at >= ACT_HOLD_MS).map(([row]) => row);
}

/**
 * How long until the next hold ends, in ms, or null when no row has a hold:
 * an empty overlay, or one with only `PENDING` rows.
 */
export function overlayNextEnd(overlay: ActOverlay, now: number): number | null {
  let next: number | null = null;
  for (const at of overlay.values()) {
    if (!Number.isFinite(at)) continue;
    const left = Math.max(0, at + ACT_HOLD_MS - now);
    if (next === null || left < next) next = left;
  }
  return next;
}

/**
 * The needs rows the feed treats as taken off, for the answer on screen.
 *
 *   - A row of the feed's own act follows the overlay. It is off while the
 *     act is at least as new as the answer's fetch (`at >= fetchedAt`), and
 *     always while the row is `PENDING`. An
 *     answer fetched after the act is the truth: a task it still holds was
 *     really reopened, so its card shows, whatever the needs mark says.
 *   - Every other row follows its `needsActs` mark, so a Done in the bell
 *     hides the feed's card at once.
 */
export function feedHiddenRows(marked: ReadonlySet<string>, overlay: ActOverlay, fetchedAt: number): Set<string> {
  const out = new Set<string>();
  for (const row of marked) if (!overlay.has(row)) out.add(row);
  for (const [row, at] of overlay) if (at >= fetchedAt) out.add(row);
  return out;
}

/**
 * Whether the feed's poll covers the needs key. Only an answer that holds a
 * needs view, from a read that did not fail, fills that key. Else the needs
 * poller keeps its own read, so the bell's counts keep their poll.
 */
export function coversNeeds(answer: Pick<FeedAnswer, "needs"> | undefined, error: string | null): boolean {
  return !!answer?.needs && error === null;
}

// ── The words ───────────────────────────────────────────────────────────────

/**
 * The member-facing name of each feed app. The needs apps keep their needs
 * names. Each feed-only app takes the label of its pane in the manifest.
 */
export const FEED_APP_NAMES: Readonly<Record<FeedApp, string>> = {
  ...APP_NAMES,
  calendar: "Calendar",
  crm: "CRM",
  people: "People",
  chat: "Chat",
  knowledge: "Knowledge",
  organization: "Organisation",
};

/** A card's icon: its app's own icon from the manifest, never a second list. */
export function feedAppIcon(app: FeedApp | string): string {
  if (Object.hasOwn(FEED_ONLY_APP_HREF, app)) {
    const href = FEED_ONLY_APP_HREF[app as keyof typeof FEED_ONLY_APP_HREF];
    return NAV_SECTIONS.flatMap((s) => s.items).find((p) => p.href === href)?.icon ?? "Circle";
  }
  return app in APP_NAMES ? appIcon(app as NeedsApp) : "Circle";
}

/** The state of a card, by kind, for the source line. A kind with no entry says none. */
export const FEED_KIND_LABELS: Readonly<Record<string, string>> = {
  overdue: "Overdue",
  due_today: "Due today",
  approval: "Waiting for your approval",
  timer_soon: "Timer ends soon",
  notification: "New activity",
  form_record: "New from a form",
  needs_reply: "Waiting for your reply",
  block_soon: "Starts soon",
  block_overlap: "Overlap",
  day_overbooked: "Day is full",
  no_plan_yet: "No plan yet",
  // The eleven MD-3 kinds (§5.9 item 6), added at once by MD-3c.
  waiting_quiet: "Waiting too long",
  stale_next: "No change",
  unblocked: "Unblocked",
  absent_on_due: "Due while you are away",
  promise_due: "You promised",
  no_answer: "No answer yet",
  // WN-5: a mail in my own mailbox that I must know about now, or today.
  email_notify: "Important mail",
  // PW-1: the one offer "Draft follow-ups for me".
  followup_offer: "Follow-up drafts",
  crm_followup_due: "Follow-up due",
  deal_quiet: "Quiet deal",
  // CRM-M7 item 3: "N deals wait too long", one row for Needs you.
  deals_waiting: "Deals waiting",
  deal_close_passed: "Close date passed",
  colleague_out: "Colleague away",
  agent_asks: "Waiting for your answer",
  // NDG-2: a chat question that got no answer in time. Its title says the rest.
  agent_ask_expired: "No answer in time",
  // WS-ALN ALN-2b: a question that waits on me by name.
  decision: "Waiting for your decision",
  // WS-55 EA-18c: the agent questions that wait on me (the "For me" list).
  agent_questions: "Waiting for your answer",
  // WS-53 CRM-Q28 item 14: the weekly CRM digest is ready in Reports.
  digest_ready: "Weekly digest",
  // WS-53 CRM-Q32-4: new questions about the CRM data, for a CRM admin.
  crm_open_questions: "Open questions",
  // WS-61 KB-9a: a question that Knowledge could not answer.
  kb_gap: "Unanswered question",
  // WS-61 KB-9b: a page of mine is past its review date, and a new page.
  doc_needs_review: "Page to review",
  doc_shared_with_me: "New page",
  // WS-61 KB-9b slice 2: a source that I connected stopped syncing.
  source_sync_failed: "Source stopped syncing",
  // WS-66 RM-2: the member's own reminders (calendar_events_reminders.md §5.6).
  reminder_due: "Reminder",
  reminder_check: "Check-back",
  reminder_unconfirmed: "Unconfirmed",
  // AO-2: an AI vendor account is out of credit or low, for the operator's admins.
  provider_alert: "AI vendor alert",
  // WS-STU I8b-1b: members ask an admin to connect a provider. No card holds it yet.
  connection_ask: "Connection ask",
  // WS-STU I10a-2b: an org connection that an app needs broke. No card holds it yet.
  connection_broken: "Connection broken",
  // LCJ-5: a connection of the org that needs an admin. OB-16a: the card of my own mailbox or calendar.
  connection_attention: "Connection needs you",
  // CSY-12: an MCP server that stopped answering the chat. No card holds it yet.
  server_down: "Server not answering",
  // WN-6: an admin invited me to link WhatsApp.
  whatsapp_invite: "Invited to WhatsApp",
  // IDLE-6d: the work that the machines I may see would do when idle.
  idle_work: "Idle work",
  // BRAIN-11: a Studio record that is past its due time and waits on me.
  record_late: "Late",
  // ORG-USAGE-4a: the totals of last week for an admin, on a Monday.
  usage_week: "Weekly usage",
};

/**
 * How a row draws a kind, when it differs from the default (ORG-USAGE-4c). A
 * kind with no entry gets one line for its meta line, and its time.
 *
 * - `whyLines: "all"` lets the meta line of the row wrap with no limit, so no
 *   part of it is lost on a narrow phone. Use it only for a line that a fixed
 *   template writes, so its length has a bound.
 * - `showTime: false` draws no time, because the time of the signal tells the
 *   member nothing.
 *
 * The owner chose this for `usage_week` on 2026-12-23 (`launch_surface.md` §12.8).
 */
export type FeedKindRow = { readonly whyLines: 1 | "all"; readonly showTime: boolean };

export const FEED_KIND_ROWS: Readonly<Record<string, Partial<FeedKindRow>>> = {
  // ORG-USAGE-4c: the totals line is long (about 100 letters), and the time is Monday 00:00.
  usage_week: { whyLines: "all", showTime: false },
};

/** The row hints of a kind, with the defaults for a kind that has no entry. */
export function feedKindRow(kind: string): FeedKindRow {
  const row = FEED_KIND_ROWS[kind];
  return { whyLines: row?.whyLines ?? 1, showTime: row?.showTime ?? true };
}

/**
 * The mark after the source line (§6.3 rules 3 and 4, MD-2b): "Updated" for a
 * card whose own facts changed, "Still open" for a seen card that turned
 * urgent. Else null.
 */
export function stateMark(card: Pick<FeedCard, "updated" | "still_open">): string | null {
  if (card.updated) return "Updated";
  if (card.still_open) return "Still open";
  return null;
}

/**
 * "My Tasks · Overdue": the app's name, a dot, and the state of the card. The
 * why line of a task due today says "Due today.", so the state stays out, and
 * the row does not say it twice (RX-5).
 */
export function sourceLine(card: Pick<FeedCard, "app" | "kind" | "chat">): string {
  const app = FEED_APP_NAMES[card.app as FeedApp] ?? card.app;
  // WAIT-2: the name of the chat says more than the fixed state, and the line
  // of a phone has room for one of them.
  if (card.chat) return `${app} · ${card.chat}`;
  const state = card.kind === "due_today" ? null : FEED_KIND_LABELS[card.kind];
  return state ? `${app} · ${state}` : app;
}

/**
 * The time at the right of the source line: WHEN, never how long. The why
 * line already says "Starts in 20 min.", so a duration here only repeats it
 * in a second format (MD-1b visual review).
 *
 * The member's own day gives the clock, through `fmtClock`, the one clock
 * that Today draws. Yesterday and tomorrow give the word. Six days either
 * side give the short weekday, such as "Mon", and older gives "12 Oct".
 *
 * A due date is a day, so a task due today gives no clock (RX-5). The stored
 * hour means nothing, and the why line says "Due today".
 *
 * A kind that `FEED_KIND_ROWS` marks `showTime: false` gives no time at all.
 */
export function cardTime(card: Pick<FeedCard, "kind" | "at">, nowMs: number): string {
  if (!card.at || !feedKindRow(card.kind).showTime) return "";
  const at = new Date(card.at);
  if (Number.isNaN(at.getTime())) return "";
  const now = new Date(nowMs);
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(at) - day(now)) / 86_400_000);
  if (days === 0) return card.kind === "due_today" ? "" : fmtClock(at);
  if (days === -1) return "Yesterday";
  if (days === 1) return "Tomorrow";
  if (Math.abs(days) <= 6) return at.toLocaleDateString(undefined, { weekday: "short" });
  return at.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** What the silence of a feed-only app can hide, in the member's words. */
const FEED_ONLY_MISSING: Readonly<Record<keyof typeof FEED_ONLY_APP_HREF, string>> = {
  calendar: "time blocks",
  crm: "follow-ups and deals",
  people: "news about colleagues",
  chat: "questions from the assistant",
  knowledge: "pages to review, new pages and unanswered questions",
  organization: "weekly usage totals",
};

/**
 * One muted line per APP that has a failed source, Calendar included. A
 * source maps to its app through `source_apps` (MD-3b), so two failed CRM
 * sources give one CRM line. An app the client does not know gives none.
 */
export function feedFailedLines(
  sources: FeedAnswer["sources"],
  sourceApps?: Readonly<Record<string, string>>,
): string[] {
  const needsFailed: Partial<Record<FailedSource, SourceState>> = {};
  const others = new Set<string>();
  for (const [source, state] of Object.entries(sources)) {
    if (state !== "failed") continue;
    const app = sourceApp(sourceApps, source);
    // The noun follows the SOURCE (reminders, time blocks), the name its app.
    // A source that `failedLines` words by itself goes first: `providers`
    // (AO-2) has no app of the client, and its line must not drop.
    if (isFailedSource(source)) needsFailed[source] = "failed";
    // An app that `failedLines` cannot word goes to the feed-only lines. CRM-FORMS S8 made `crm` a needs
    // app too, and the feed-only `crm` source must keep its own line.
    else if (isFailedSource(app)) needsFailed[app] = "failed";
    else others.add(app);
  }
  const lines = failedLines(needsFailed);
  for (const app of Object.keys(FEED_ONLY_MISSING) as (keyof typeof FEED_ONLY_MISSING)[]) {
    if (others.has(app)) {
      lines.push(`${FEED_APP_NAMES[app]} did not answer, so its ${FEED_ONLY_MISSING[app]} may be missing.`);
    }
  }
  return lines;
}

// ── Handled and the honest summary (§6.7, MD-2c) ────────────────────────────

/**
 * Who closed a Handled entry, in the member's words (the `by` table). The
 * server sends the kind and a name, and the client writes the words. A name
 * the server left out reads as the bell's "Somebody", never a blank.
 */
export function handledBy(by: HandledBy): string {
  switch (by.kind) {
    case "you":
      return "You";
    case "person":
      return by.name ?? "Somebody";
    case "agent":
      return by.name ?? "An agent";
    case "system":
      return productName();
    case "rules":
      return "Email rules";
  }
}

/** "You · 09:30": who closed it, then the time in the card's own clock (`cardTime`). */
export function handledMeta(entry: Pick<HandledEntry, "by" | "at">, nowMs: number | null): string {
  const time = nowMs === null ? "" : cardTime({ kind: "handled", at: entry.at }, nowMs);
  return time ? `${handledBy(entry.by)} · ${time}` : handledBy(entry.by);
}

/** The groups that count as "need you" in the summary (§6.7). */
const NEEDS_GROUPS: ReadonlySet<FeedGroupId> = new Set(["now", "needs_you"]);

/**
 * "N things need you", from the feed (§6.7): the open cards of Now and Needs
 * you, after the client's own hides. `marked` is the needs rows an act took
 * off (`cardHidden`), and `hidden` is the cards a menu act hid. So a snoozed
 * card leaves this count, while the bell still counts it (§6.3).
 */
export function feedNeedsCount(
  answer: Pick<FeedAnswer, "cards">,
  marked: ReadonlySet<string>,
  hidden: ReadonlySet<string>,
): number {
  const open = new Set<string>();
  for (const c of answer.cards) {
    if (NEEDS_GROUPS.has(c.group) && !hidden.has(c.signal_id) && !cardHidden(c, marked)) open.add(c.signal_id);
  }
  return open.size;
}

/**
 * Whether the summary may say "The rest is handled." (§6.7). Only when
 * Handled is not empty, the server says no Handled read failed
 * (`handled_ok`), no source of the feed failed, and no source is capped. A
 * failed source silences the claim, as NS-3 does, because a card of that
 * source may be missing. A capped source does the same (fix round 1): its
 * count is a floor, and more cards wait behind it.
 */
export function handledClaim(
  answer: Pick<FeedAnswer, "handled" | "handled_ok" | "sources" | "capped" | "source_apps">,
): boolean {
  return (
    answer.handled.length > 0 &&
    answer.handled_ok &&
    feedFailedLines(answer.sources, answer.source_apps).length === 0 &&
    answer.capped.length === 0
  );
}

/** Open the one chat of a My Day item (NDG-4). The rules of the answer are in `itemChat.ts`. */
export function askOpenChat(signalId: string, ask: typeof fetch = fetch): Promise<Response> {
  return ask("/api/shell/feed/open-chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ signal_id: signalId }),
  });
}

/** Ask where the item of a WhatsApp link is (WN-4). The rules of the answer
 * are in `app/open/lib/openItem.ts`. */
export function askOpenItem(item: string, ask: typeof fetch = fetch): Promise<Response> {
  return ask("/api/shell/feed/open-item", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ item }),
  });
}
