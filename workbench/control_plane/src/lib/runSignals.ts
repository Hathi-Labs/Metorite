/**
 * runSignals — the signals of an assistant run outside its open chat
 * (WS-51 S5, `project-docs/specs/chat_run_continuity.md` §4 S5).
 *
 * Four signals, one source. Each reads the S1 store (`lib/liveRuns.ts`) and
 * the S2 `state`, plus this tab's own runs. Nothing here polls, and nothing
 * here adds a data path: every thread id comes from `/chat/active-sessions`,
 * which the server already filters for this member and org.
 *
 *   1. **Unread.** A run that leaves the live list while the member does not
 *      look at its chat marks that chat unread. Opening the chat clears it.
 *   2. **The toast.** One toast per finished run, "<Agent> finished · Open",
 *      never for the open chat.
 *   3. **The hidden tab.** The title and the favicon carry the count.
 *   4. **The phone pill.** The newest live run, with its step.
 *
 * **Where unread lives: in this browser, per member and org.** The map sits in
 * the member's own chat namespace (scope `<email>|<orgId>`, kind `unread`),
 * and `chatKey("unread")` builds its key. So it follows the rules of every
 * chat cache (PR #652): a switch of account or org reads another map and
 * deletes nothing, and a sign-out clears it with the rest of that account. The cost: a reply read on
 * the phone stays unread on the laptop. The server keeps no read state, and
 * a server `read_at` would need a table, an RLS policy and a migration for a
 * dot. The spec asks for none of that, so this is the smallest correct store.
 *
 * **What "looks at" means.** A chat is open while an `AgentChat` shows it
 * (`markChatOpen`). The member looks at it while it is open AND the tab is
 * visible. A run that ends in an open chat of a hidden tab marks it unread, so
 * the hidden tab's title can say "New reply", and no toast shows for it.
 * The tab shows again with the chat open, and that clears it.
 *
 * Fence (R7): `runSignals.test.ts`.
 */

import type { ActivityRow } from "@/lib/runActivity";
import { UNREAD_EVENT, chatKey } from "@/lib/sessions";
import { productName } from "@/lib/brand";

// ── The unread map ───────────────────────────────────────────────────────────

/** One chat with a reply the member has not read. */
export type UnreadEntry = {
  /** When the run ended, epoch ms. */
  at: number;
  /** The agent's slug, for the dot's app and the toast's name. */
  agent: string;
  /** The chat's title when the run ended, or null. */
  title: string | null;
  /** The run, by its start time. Two tabs that see one run end agree on it. */
  run: string | null;
  /** A toast already showed for this run, in some tab of this browser. */
  toasted: boolean;
};

export type UnreadMap = Readonly<Record<string, UnreadEntry>>;

/** The most chats the map keeps. The oldest go first. */
export const UNREAD_MAX = 50;
/** An unread chat that nobody opens for this long leaves the map. */
export const UNREAD_TTL_MS = 7 * 24 * 60 * 60 * 1000;

const EMPTY_MAP: UnreadMap = Object.freeze({});

/** The map from its stored text. A bad entry is dropped, never trusted. */
export function parseUnread(raw: string | null): UnreadMap {
  if (!raw) return EMPTY_MAP;
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return EMPTY_MAP;
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) return EMPTY_MAP;
  const out: Record<string, UnreadEntry> = {};
  for (const [id, v] of Object.entries(data as Record<string, unknown>)) {
    const e = v as Partial<UnreadEntry> | null;
    if (!id || !e || typeof e !== "object" || typeof e.at !== "number" || !Number.isFinite(e.at)) continue;
    out[id] = {
      at: e.at,
      agent: typeof e.agent === "string" && e.agent ? e.agent : "unknown",
      title: typeof e.title === "string" ? e.title : null,
      run: typeof e.run === "string" ? e.run : null,
      toasted: e.toasted === true,
    };
  }
  return Object.keys(out).length ? Object.freeze(out) : EMPTY_MAP;
}

/** Keep the map small: drop what is too old, then keep the newest. */
export function pruneUnread(map: UnreadMap, now: number): Record<string, UnreadEntry> {
  const kept = Object.entries(map)
    .filter(([, e]) => now - e.at < UNREAD_TTL_MS)
    .sort(([, a], [, b]) => b.at - a.at)
    .slice(0, UNREAD_MAX);
  return Object.fromEntries(kept);
}

let _cacheKey: string | null = null;
let _cacheRaw: string | null = null;
let _cache: UnreadMap = EMPTY_MAP;
/** The cached view holds no expired entry until this time, epoch ms. */
let _cacheValidUntil = Infinity;

/** The entries younger than the TTL, and when the next one expires. */
function _fresh(map: UnreadMap, now: number): { view: UnreadMap; validUntil: number } {
  let validUntil = Infinity;
  const kept: Record<string, UnreadEntry> = {};
  let dropped = false;
  for (const [id, e] of Object.entries(map)) {
    const ends = e.at + UNREAD_TTL_MS;
    if (now >= ends) {
      dropped = true;
      continue;
    }
    kept[id] = e;
    if (ends < validUntil) validUntil = ends;
  }
  if (!dropped) return { view: map, validUntil };
  return { view: Object.keys(kept).length ? Object.freeze(kept) : EMPTY_MAP, validUntil };
}

function _storageOn(): boolean {
  return typeof window !== "undefined" && typeof localStorage !== "undefined";
}

/**
 * The bound member's unread map. A stable reference while the stored text is
 * the same, so `useSyncExternalStore` can read it. Empty while no member
 * scope is bound: an unknown viewer reads nobody's map. An entry older than
 * the TTL does not count, even before a write prunes it.
 */
export function getUnread(now: number = Date.now()): UnreadMap {
  const key = chatKey("unread");
  if (!key || !_storageOn()) return EMPTY_MAP;
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(key);
  } catch {
    raw = null;
  }
  if (key === _cacheKey && raw === _cacheRaw && now < _cacheValidUntil) return _cache;
  const fresh = _fresh(key === _cacheKey && raw === _cacheRaw ? _cache : parseUnread(raw), now);
  _cacheKey = key;
  _cacheRaw = raw;
  _cache = fresh.view;
  _cacheValidUntil = fresh.validUntil;
  return _cache;
}

/** The server snapshot for `useSyncExternalStore`: always empty. */
export function getServerUnread(): UnreadMap {
  return EMPTY_MAP;
}

const _unreadListeners = new Set<() => void>();

function _notifyUnread(): void {
  _unreadListeners.forEach((l) => l());
}

function _writeUnread(map: UnreadMap, now: number): void {
  const key = chatKey("unread");
  if (!key || !_storageOn()) return;
  const next = pruneUnread(map, now);
  try {
    if (Object.keys(next).length === 0) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(next));
  } catch {
    /* storage full or off: the dot is lost, and nothing breaks */
  }
  _notifyUnread();
}

/** Subscribe to the unread map: this tab's writes, and another tab's. */
export function subscribeUnread(listener: () => void): () => void {
  _unreadListeners.add(listener);
  const canListen = typeof window !== "undefined" && typeof window.addEventListener === "function";
  const onEvent = () => listener();
  if (canListen) {
    window.addEventListener("storage", onEvent);
    window.addEventListener(UNREAD_EVENT, onEvent);
  }
  return () => {
    _unreadListeners.delete(listener);
    if (canListen) {
      window.removeEventListener("storage", onEvent);
      window.removeEventListener(UNREAD_EVENT, onEvent);
    }
  };
}

/** The member opened this chat: it is read. True when it was unread. */
export function clearUnread(threadId: string, now: number = Date.now()): boolean {
  const cur = getUnread();
  if (!(threadId in cur)) return false;
  const next: Record<string, UnreadEntry> = { ...cur };
  delete next[threadId];
  _writeUnread(next, now);
  return true;
}

// ── Which chats are open ─────────────────────────────────────────────────────
//
// An `AgentChat` that shows a thread holds it open. A count per thread, so two
// views of one chat (a rail and /chat in one tab) release it only when both go.

const _open = new Map<string, number>();
let _openSnapshot: ReadonlySet<string> = new Set();
const _openListeners = new Set<() => void>();

function _publishOpen(): void {
  _openSnapshot = new Set(_open.keys());
  _openListeners.forEach((l) => l());
}

function _tabVisible(): boolean {
  return typeof document === "undefined" || document.visibilityState !== "hidden";
}

/**
 * Hold a chat open while it shows. Opening it clears its unread mark when the
 * tab is visible. Returns the release.
 */
export function markChatOpen(threadId: string): () => void {
  if (!threadId) return () => {};
  _open.set(threadId, (_open.get(threadId) ?? 0) + 1);
  if (_open.get(threadId) === 1) _publishOpen();
  if (_tabVisible()) {
    clearUnread(threadId);
    heartbeatOpenChats();
  }
  let released = false;
  return () => {
    if (released) return;
    released = true;
    const n = (_open.get(threadId) ?? 1) - 1;
    if (n > 0) {
      _open.set(threadId, n);
    } else {
      _open.delete(threadId);
      _dropHeartbeat(threadId);
      _publishOpen();
    }
  };
}

export function isChatOpen(threadId: string): boolean {
  return _open.has(threadId);
}

/** The open chats. A stable reference while unchanged. */
export function getOpenChats(): ReadonlySet<string> {
  return _openSnapshot;
}

const NO_OPEN: ReadonlySet<string> = new Set();
export function getServerOpenChats(): ReadonlySet<string> {
  return NO_OPEN;
}

export function subscribeOpenChats(listener: () => void): () => void {
  _openListeners.add(listener);
  return () => {
    _openListeners.delete(listener);
  };
}

// ── Open in another tab ──────────────────────────────────────────────────────
//
// A chat that shows in a visible tab writes a heartbeat into the member's own
// namespace (`chatKey("open")`), on each poll of that tab. Another tab of the
// same browser reads it, and a run that ends in that chat is read there: no
// unread mark here, and no toast. A hidden tab writes nothing, so its beat
// goes stale and the chat counts as not looked at.

/** A beat younger than this means "open and visible in some tab". */
export const OPEN_ELSEWHERE_TTL_MS = 12_000;

function _readBeats(): Record<string, number> {
  const key = chatKey("open");
  if (!key || !_storageOn()) return {};
  try {
    const data = JSON.parse(localStorage.getItem(key) ?? "{}") as unknown;
    if (!data || typeof data !== "object" || Array.isArray(data)) return {};
    const out: Record<string, number> = {};
    for (const [id, t] of Object.entries(data as Record<string, unknown>)) {
      if (typeof t === "number" && Number.isFinite(t)) out[id] = t;
    }
    return out;
  } catch {
    return {};
  }
}

function _writeBeats(beats: Record<string, number>, now: number): void {
  const key = chatKey("open");
  if (!key || !_storageOn()) return;
  const kept = Object.fromEntries(Object.entries(beats).filter(([, t]) => now - t < OPEN_ELSEWHERE_TTL_MS));
  try {
    if (Object.keys(kept).length === 0) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(kept));
  } catch {
    /* storage off: another tab may toast a chat open here, and nothing breaks */
  }
}

/** Refresh the beat of each chat open in this tab, while the tab shows. */
export function heartbeatOpenChats(now: number = Date.now()): void {
  if (_open.size === 0 || !_tabVisible()) return;
  const beats = _readBeats();
  for (const id of _open.keys()) beats[id] = now;
  _writeBeats(beats, now);
}

function _dropHeartbeat(threadId: string): void {
  const beats = _readBeats();
  if (!(threadId in beats)) return;
  delete beats[threadId];
  _writeBeats(beats, Date.now());
}

/** True when a chat shows in a visible tab of this browser, by its beat. */
export function openElsewhere(threadId: string, now: number = Date.now()): boolean {
  const t = _readBeats()[threadId];
  return typeof t === "number" && now - t < OPEN_ELSEWHERE_TTL_MS;
}

// ── Finished runs ────────────────────────────────────────────────────────────

/** A run as the tracker saw it in the last list. */
export type RunSeen = {
  threadId: string;
  agentName: string;
  title: string | null;
  /**
   * The run's identity: its start time from the server, or for a question
   * with no live run, `ask:<thread>:<kind>`. Null for a run of this tab.
   */
  run: string | null;
  /** A question with no live run behind it (S2 `parked`). It never "finishes". */
  parked: boolean;
};

/** A run that ended, for the toast. */
export type FinishedRun = {
  threadId: string;
  agent: string;
  title: string | null;
  /** It left the list just after an outage: a restart likely stopped it. */
  interrupted?: boolean;
};

/**
 * How many complete polls in a row must lack a run before it counts as
 * ended. One lost poll is common during a deploy (`lib/gatewayFetch.ts`
 * records two in a row), so one miss is never enough.
 */
export const MISSES_TO_FINISH = 2;

/** A run that leaves the list this soon after an outage was interrupted. */
export const RESTART_WINDOW_MS = 90_000;

let _gen: number | null = null;
let _prev = new Map<string, RunSeen>();
/** Runs that missed one or more complete polls, with the count of misses. */
const _missing = new Map<string, { run: RunSeen; misses: number }>();
const _seenOnServer = new Set<string>();
/** Runs that ended while the tab was hidden. Their toast waits for the tab. */
const _toastQueue = new Map<string, FinishedRun>();

/** The part of a server row that the tracker reads. */
export type ObservedRun = {
  threadId: string;
  agentName?: string | null;
  title?: string | null;
  startedAt?: string | null;
  state?: "running" | "needs_input";
  askKind?: string | null;
};

export type ObserveInput = {
  /** `liveRunsGeneration()`: a new member resets the tracker. */
  generation: number;
  /** A COMPLETE list. The poller never publishes a partial one. */
  server: readonly ObservedRun[];
  localIds: Iterable<string>;
  localAgent: (threadId: string) => string | undefined;
  localTitle: (threadId: string) => string | null | undefined;
  /** The tab is visible. */
  visible: boolean;
  now: number;
  /** `liveRunsDegradedAt()`: when a poll last failed or came back partial. */
  degradedAt?: number;
};

/** A run's identity, stable across polls and across tabs. */
export function runIdentity(r: ObservedRun): string {
  return r.startedAt ? r.startedAt : `ask:${r.threadId}:${r.askKind ?? ""}`;
}

/**
 * Compare this list with the last ones. A run that is missing from
 * `MISSES_TO_FINISH` complete lists in a row has ended, and it marks its chat
 * unread, unless the member looks at that chat now, here or in another tab.
 * Returns the runs to toast now. A run of a hidden tab waits for
 * `onTabVisible`.
 */
export function observeRuns(input: ObserveInput): FinishedRun[] {
  if (input.generation !== _gen) {
    // A new member: the list emptied because the member changed, not because
    // every run ended. Start again, and finish nothing.
    _gen = input.generation;
    _prev = new Map();
    _missing.clear();
    _seenOnServer.clear();
    _toastQueue.clear();
  }
  // No member scope yet: nowhere to mark a finish. Hold the last list as it
  // is, so the runs that end now still count once the scope binds.
  if (!chatKey("unread")) return [];
  if (input.visible) heartbeatOpenChats(input.now);

  const next = new Map<string, RunSeen>();
  for (const r of input.server) {
    if (next.has(r.threadId)) continue;
    _seenOnServer.add(r.threadId);
    const named = r.agentName && r.agentName !== "unknown" ? r.agentName : input.localAgent(r.threadId);
    next.set(r.threadId, {
      threadId: r.threadId,
      agentName: named ?? r.agentName ?? "unknown",
      title: r.title ?? input.localTitle(r.threadId) ?? null,
      run: runIdentity(r),
      parked: r.state === "needs_input" && !r.startedAt,
    });
  }
  for (const id of input.localIds) {
    if (next.has(id)) continue;
    const before = _prev.get(id) ?? _missing.get(id)?.run;
    next.set(id, {
      threadId: id,
      agentName: input.localAgent(id) ?? before?.agentName ?? "unknown",
      title: input.localTitle(id) ?? before?.title ?? null,
      run: before?.run ?? null,
      parked: false,
    });
  }

  const ended: RunSeen[] = [];
  // A run back in the list was never gone.
  for (const id of next.keys()) _missing.delete(id);
  // A run missing again: one more miss.
  for (const [id, m] of [..._missing]) {
    m.misses += 1;
    if (m.misses >= MISSES_TO_FINISH) {
      _missing.delete(id);
      ended.push(m.run);
    }
  }
  // A run missing for the first time. Only a run the server listed once can
  // end: a run that only this tab knew can drop out of its set while it runs.
  // A question with no live run never ends: an answer or an expiry is no reply.
  for (const [id, run] of _prev) {
    if (next.has(id) || _missing.has(id) || !_seenOnServer.has(id) || run.parked) continue;
    if (MISSES_TO_FINISH <= 1) ended.push(run);
    else _missing.set(id, { run, misses: 1 });
  }
  _prev = next;
  for (const run of ended) _seenOnServer.delete(run.threadId);
  const interrupted =
    typeof input.degradedAt === "number" && input.degradedAt > 0 && input.now - input.degradedAt < RESTART_WINDOW_MS;
  return _settle(ended, input.visible, input.now, interrupted);
}

function _settle(left: readonly RunSeen[], visible: boolean, now: number, interrupted: boolean): FinishedRun[] {
  if (left.length === 0) return [];
  const map: Record<string, UnreadEntry> = { ...getUnread(now) };
  const toasts: FinishedRun[] = [];
  for (const run of left) {
    const id = run.threadId;
    const open = isChatOpen(id);
    if ((open && visible) || (!open && openElsewhere(id, now))) {
      // The member watched it end, here or in another tab. It is read.
      delete map[id];
      continue;
    }
    const finished: FinishedRun = { threadId: id, agent: run.agentName, title: run.title, interrupted };
    // Another tab of this browser saw the same run end, and showed its toast.
    const sameRun = map[id] && run.run !== null && map[id].run === run.run;
    const alreadyToasted = Boolean(sameRun && map[id].toasted);
    const toastNow = !open && visible && !alreadyToasted;
    map[id] = {
      at: sameRun ? map[id].at : now,
      agent: run.agentName,
      title: run.title,
      run: run.run,
      // The open chat never gets a toast (it is the member's own chat).
      toasted: open || alreadyToasted || toastNow,
    };
    if (toastNow) toasts.push(finished);
    else if (!open && !alreadyToasted) _toastQueue.set(id, finished);
  }
  _writeUnread(map, now);
  return toasts;
}

/**
 * The tab shows again. The open chats are read now. A run that ended while the
 * tab was hidden gets its one toast, unless another tab showed it or the
 * member opened the chat since. Returns the runs to toast.
 */
export function onTabVisible(now: number = Date.now()): FinishedRun[] {
  for (const id of _open.keys()) clearUnread(id, now);
  heartbeatOpenChats(now);
  if (_toastQueue.size === 0) return [];
  const cur = getUnread(now);
  const toasts: FinishedRun[] = [];
  for (const [id, run] of _toastQueue) {
    const e = cur[id];
    if (e && !e.toasted && !isChatOpen(id) && !openElsewhere(id, now)) toasts.push(run);
  }
  _toastQueue.clear();
  if (toasts.length) {
    const next: Record<string, UnreadEntry> = { ...cur };
    for (const t of toasts) next[t.threadId] = { ...next[t.threadId], toasted: true };
    _writeUnread(next, now);
  }
  return toasts;
}

/** How long the finished toast stays: long enough to reach Open. */
export const FINISHED_TOAST_MS = 8_000;

export type FinishedToast = {
  key: string;
  title: string;
  description?: string;
  actionLabel: string;
  timeout: number;
};

/** The toast of one finished run: "Metorite finished", the chat title, and Open. One name for the assistant (WAIT-2, D99), never an agent's. */
export function finishedToast(run: FinishedRun): FinishedToast {
  const title = run.title?.trim();
  return {
    key: `run-finished:${run.threadId}`,
    title: run.interrupted ? `${productName()} was interrupted` : `${productName()} finished`,
    description: title || undefined,
    actionLabel: "Open",
    timeout: FINISHED_TOAST_MS,
  };
}

/** More finished runs than this in one batch show ONE summary toast. */
export const TOAST_EACH_MAX = 2;

/** The key of the summary toast. A second batch replaces it in place. */
export const SUMMARY_TOAST_KEY = "run-finished:summary";

export type ToastPlan =
  | { kind: "each"; toasts: { run: FinishedRun; toast: FinishedToast }[] }
  | { kind: "summary"; toast: FinishedToast };

/**
 * The toasts of one batch. Up to `TOAST_EACH_MAX` runs get one toast each.
 * More get one summary, "N assistants finished", whose Open shows the
 * activity panel, where every one of them waits as a "New reply" row.
 */
export function toastPlan(runs: readonly FinishedRun[]): ToastPlan {
  if (runs.length <= TOAST_EACH_MAX) {
    return { kind: "each", toasts: runs.map((run) => ({ run, toast: finishedToast(run) })) };
  }
  return {
    kind: "summary",
    toast: {
      key: SUMMARY_TOAST_KEY,
      title: `${runs.length} assistants finished`,
      actionLabel: "Open",
      timeout: FINISHED_TOAST_MS,
    },
  };
}

// ── The hidden tab ───────────────────────────────────────────────────────────

/** The product name in the tab title. */
export const TAB_BRAND = productName();

/**
 * The hidden tab's title, or null for the page's own. "Needs you" wins over
 * "New reply", the order of `runBadge`.
 */
export function attentionTitle(needsInput: number, unread: number): string | null {
  if (needsInput > 0) return `(${needsInput}) Needs you · ${TAB_BRAND}`;
  if (unread > 0) return `(${unread}) New reply · ${TAB_BRAND}`;
  return null;
}

/**
 * The favicon variants with a dot, made once and kept in `public/`. A swap of
 * the link costs nothing. A canvas drawn on each poll would cost a paint.
 *
 * ⚠️ Each link takes the twin of its own kind (owner, 2026-11-01: the hidden
 * tab's icon "looks weird"). The PNG's comet is black, and a dark tab strip
 * lost it, so only the dot showed. The SVG twins switch the comet to white
 * in a dark frame, as `app/icon.svg` does. The PNGs stay for the `.ico`
 * link, for a browser with no SVG icon.
 */
export const FAVICON_NEEDS = "/favicon-needs.png";
export const FAVICON_REPLY = "/favicon-reply.png";
export const FAVICON_NEEDS_SVG = "/favicon-needs.svg";
export const FAVICON_REPLY_SVG = "/favicon-reply.svg";

export function attentionFavicon(needsInput: number, unread: number, vector = false): string | null {
  if (needsInput > 0) return vector ? FAVICON_NEEDS_SVG : FAVICON_NEEDS;
  if (unread > 0) return vector ? FAVICON_REPLY_SVG : FAVICON_REPLY;
  return null;
}

/** The link held an SVG icon (`app/icon.svg`). */
function isVectorIcon(href: string | null, type: string | null): boolean {
  return type === "image/svg+xml" || /\.svg(?:[?#]|$)/.test(href ?? "");
}

/** The part of a `<link>` that the swap touches. */
export type IconLink = {
  getAttribute(name: string): string | null;
  setAttribute(name: string, value: string): void;
  remove?: () => void;
};

/** The part of `document` that the tab signal touches. A test passes a fake. */
export type TabDocument = {
  title: string;
  visibilityState: string;
  querySelectorAll(selector: string): ArrayLike<IconLink>;
  createElement(tag: "link"): IconLink;
  head: { appendChild(node: IconLink): unknown };
};

let _savedTitle: string | null = null;
let _savedIcons: { el: IconLink; href: string | null; type: string | null }[] | null = null;
let _addedIcon: IconLink | null = null;

/**
 * Set or restore the title and the favicon. A hidden tab with something for
 * the member shows the count and the dot. A visible tab, or a quiet one, gets
 * back exactly what it had. Idempotent, so every poll may call it.
 */
export function applyTabSignal(doc: TabDocument, needsInput: number, unread: number): void {
  const hidden = doc.visibilityState === "hidden";
  const title = hidden ? attentionTitle(needsInput, unread) : null;
  const icon = hidden ? attentionFavicon(needsInput, unread) : null;

  if (title) {
    if (_savedTitle === null) _savedTitle = doc.title;
    if (doc.title !== title) doc.title = title;
  } else if (_savedTitle !== null) {
    doc.title = _savedTitle;
    _savedTitle = null;
  }

  if (icon) {
    if (_savedIcons === null) {
      const links = Array.from(doc.querySelectorAll('link[rel~="icon"]'));
      _savedIcons = links.map((el) => ({ el, href: el.getAttribute("href"), type: el.getAttribute("type") }));
      if (links.length === 0) {
        _addedIcon = doc.createElement("link");
        _addedIcon.setAttribute("rel", "icon");
        doc.head.appendChild(_addedIcon);
      }
    }
    // A link the swap added is SVG: every browser that runs this page draws one.
    const targets = _addedIcon
      ? [{ el: _addedIcon, vector: true }]
      : _savedIcons.map((s) => ({ el: s.el, vector: isVectorIcon(s.href, s.type) }));
    for (const { el, vector } of targets) {
      const href = attentionFavicon(needsInput, unread, vector) ?? icon;
      const type = vector ? "image/svg+xml" : "image/png";
      if (el.getAttribute("href") !== href) el.setAttribute("href", href);
      if (el.getAttribute("type") !== type) el.setAttribute("type", type);
    }
  } else if (_savedIcons !== null) {
    for (const { el, href, type } of _savedIcons) {
      if (href !== null) el.setAttribute("href", href);
      if (type !== null) el.setAttribute("type", type);
    }
    _addedIcon?.remove?.();
    _addedIcon = null;
    _savedIcons = null;
  }
}

// ── The phone pill ───────────────────────────────────────────────────────────

/** The pill's words when the server sends no step. */
export const PILL_WORKING = "Working";

/** The pill's text: "Metorite · <step or Working>", or the ask. */
export function pillText(row: Pick<ActivityRow, "state" | "lastStep">): string {
  const what = row.state === "needs_input" ? "Needs your answer" : row.lastStep?.trim() || PILL_WORKING;
  return `${productName()} · ${what}`;
}

export type PillModel = { row: ActivityRow; more: number; text: string };

/**
 * What the pill shows: the newest live run that is not an open chat, and how
 * many more run. `rows` come newest first (`activityRows`). Null hides it.
 */
export function pillModel(rows: readonly ActivityRow[], open: ReadonlySet<string>): PillModel | null {
  const live = rows.filter((r) => r.state !== "new_reply" && !open.has(r.threadId));
  if (live.length === 0) return null;
  const row = live[0];
  return { row, more: live.length - 1, text: pillText(row) };
}

// ── Tests only ───────────────────────────────────────────────────────────────

/** Tests only: forget the tracker, the open chats and the saved tab state. */
export function _resetRunSignalsForTests(): void {
  _gen = null;
  _prev = new Map();
  _missing.clear();
  _seenOnServer.clear();
  _toastQueue.clear();
  _open.clear();
  _openSnapshot = new Set();
  _cacheKey = null;
  _cacheRaw = null;
  _cache = EMPTY_MAP;
  _cacheValidUntil = Infinity;
  _savedTitle = null;
  _savedIcons = null;
  _addedIcon = null;
}
