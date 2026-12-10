/**
 * liveRuns — the ONE poller of `/api/chat/active-sessions` for the whole app.
 *
 * Until WS-51 S1 every mounted `useActiveSessions()` ran its own 5 s loop.
 * Five surfaces mount it (the shell's phone nav, /chat, and three assistant
 * rails), so one open tab sent up to five identical requests every 5 s, and
 * the sidebar had no count at all. Now one module-level loop serves every
 * subscriber. It polls every `VISIBLE_MS` while the tab is visible and every
 * `HIDDEN_MS` while it is hidden, and it stops when the last subscriber
 * leaves. Owning spec: `project-docs/specs/chat_run_continuity.md` §4 S1.
 *
 * Memory only. Nothing here reaches `localStorage`: a run list names another
 * member's threads in the same org. It is bound to the signed-in member like
 * the read cache: `bindIdentity` in `lib/dataCache.ts` empties it through
 * `onClear`, so it never rests on a page reload alone.
 *
 * Fence (R7): `liveRuns.test.ts` — one fetch for N subscribers, and the
 * hidden-tab interval.
 */

import { RUNS_PARTIAL_HEADER } from "@/lib/activeSessionsPath";
import { onClear } from "@/lib/dataCache";

/**
 * `needs_input`: the run waits on the member's answer to a card, or it parked
 * and an answer starts a new run (WS-51 S2, `chat_run_continuity.md` §4 S2).
 * A row with no state is `running`.
 */
export type RunState = "running" | "needs_input";

export type LiveRun = {
  threadId: string;
  /** The agent's slug. "unknown" when the run started before its session row. */
  agentName: string;
  title?: string | null;
  startedAt?: string | null;
  state?: RunState;
  /** The kind of card that waits, when `state` is `needs_input`. */
  askKind?: string | null;
  /**
   * A run runs for this thread (owner report, 2026-10-19). False on a
   * `needs_input` row whose run ended: the card waits, and an answer starts a
   * new run. The open chat calls that `parked` (`lib/runStatus.ts`). Absent
   * from an older gateway.
   */
  live?: boolean;
  /**
   * The run's own id, stable for the whole run (re-review of #1171). The open
   * chat keys the run by it (`runKeyOf` in `lib/runStatus.ts`). Absent from an
   * older gateway, and on a parked question.
   */
  runId?: string;
  /**
   * RESUME-3b: on a parked row, the id of the run that parked on its card.
   * A late Approve of case A goes on under that id, so the open chat reads
   * the run that the list names next as the same run (`lib/runStatus.ts`).
   * Only a gateway with both resume flags on for the org sends it.
   */
  parkedRunId?: string;
  /**
   * RESUME-3d: on the row of a live continuation run (a late Approve), its
   * reply row. A tab that did not get the 200 replays the run into that row
   * (`lib/runStatus.ts`). Only a gateway with both resume flags on for the
   * org sends it.
   */
  messageId?: string;
  /**
   * The run's latest step, such as "Search tasks" (WS-51 S3). Plain text that
   * the server caps at 60 characters. The panel draws it as text, never HTML.
   */
  lastStep?: string | null;
};

/** The longest step this store keeps, whatever the server sends. */
export const LAST_STEP_MAX = 60;

function _step(v: unknown): string | null {
  if (typeof v !== "string") return null;
  const s = v.replace(/\s+/g, " ").trim();
  if (!s) return null;
  return s.length > LAST_STEP_MAX ? `${s.slice(0, LAST_STEP_MAX - 1)}…` : s;
}

export const VISIBLE_MS = 5_000;
export const HIDDEN_MS = 30_000;
const ENDPOINT = "/api/chat/active-sessions";
const TIMEOUT_MS = 5_000;

const EMPTY: readonly LiveRun[] = Object.freeze([]);

let _runs: readonly LiveRun[] = EMPTY;
let _key = "";
const _listeners = new Set<() => void>();
let _timer: ReturnType<typeof setTimeout> | null = null;
let _inflight = false;
let _onVisibility: (() => void) | null = null;
/** Hear each COMPLETE poll, with the time it started (`lib/runStatus.ts`). */
const _pollListeners = new Set<(at: number) => void>();
/** A poll was asked for while one was in flight: run one more after it. */
let _again = false;
/** When the poll in flight started, epoch ms. */
let _inflightAt = 0;
/** A poll this young answers an ask made during it: no second request. */
const FRESH_MS = 250;
/** The least wait before a poll that an ask during a poll owes. */
export const AGAIN_GAP_MS = 1_000;
/** Bumped when the member changes. A poll that started under an older
 *  generation belongs to the member who asked, and publishes nothing. */
let _generation = 0;
/** How many surfaces want each run's step (WS-51 S3): the open panel. */
let _stepWanters = 0;
/** When a poll last failed or came back partial, epoch ms. 0 is never. */
let _degradedAt = 0;
/**
 * The last poll was refused (401 or 403), so the loop stopped (task 6025): no
 * wait changes that answer. The next ask starts it again: a chat that opens,
 * a tab that comes back, or another member. Fence: `liveRuns.test.ts`.
 */
let _refused = false;

/**
 * The poll's address. The step costs the server a stream read per run, so the
 * poll asks for it (`?steps=1`) only while a surface wants it. The badges need
 * only the counts, so the 5 s poll stays as cheap as it was.
 */
export function pollUrl(): string {
  return _stepWanters > 0 ? `${ENDPOINT}?steps=1` : ENDPOINT;
}

/**
 * Ask for each run's step while a surface shows it: the activity panel, while
 * it is open. Polls at once, so the steps show without a 5 s wait. Returns
 * the release.
 */
export function wantLiveSteps(): () => void {
  _stepWanters += 1;
  if (_stepWanters === 1 && _listeners.size > 0) void _poll();
  let released = false;
  return () => {
    if (released) return;
    released = true;
    _stepWanters = Math.max(0, _stepWanters - 1);
  };
}

function _hidden(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "hidden";
}

/** The wait before the next poll: slower while the tab is hidden. */
export function pollIntervalMs(): number {
  return _hidden() ? HIDDEN_MS : VISIBLE_MS;
}

function _schedule(ms: number): void {
  if (_timer) clearTimeout(_timer);
  _timer = _listeners.size > 0 ? setTimeout(() => void _poll(), ms) : null;
}

function _publish(runs: readonly LiveRun[]): void {
  // Same contents → same reference, so a subscriber that puts the list in a
  // dependency array does not loop (React #185, see useActiveSessions).
  const key = runs
    .map((r) => `${r.threadId}:${r.agentName}:${r.title ?? ""}:${r.state ?? "running"}:${r.live === false ? "parked" : ""}:${r.runId ?? ""}:${r.startedAt ?? ""}:${r.lastStep ?? ""}:${r.parkedRunId ?? ""}:${r.messageId ?? ""}`)
    .sort()
    .join("\n");
  if (key === _key) return;
  _key = key;
  _runs = runs.length ? Object.freeze([...runs]) : EMPTY;
  _listeners.forEach((l) => l());
}

async function _poll(): Promise<void> {
  if (_listeners.size === 0) return;
  // One request at a time. A visibility change during a slow request must
  // not start a second one beside it.
  // A poll that started a moment ago answers this ask too.
  if (_inflight) { if (Date.now() - _inflightAt > FRESH_MS) _again = true; return; }
  _inflight = true;
  const generation = _generation;
  const startedAt = Date.now();
  _inflightAt = startedAt;
  let complete = false;
  try {
    const res = await fetch(pollUrl(), { signal: AbortSignal.timeout(TIMEOUT_MS) });
    // A partial list (WS-51 S5) may lack runs that still run. Keep the last
    // list: a reader that compares lists must never see an outage as "every
    // run ended".
    const partial = Boolean(res.headers?.get?.(RUNS_PARTIAL_HEADER));
    if (!res.ok || partial) _degradedAt = Date.now();
    _refused = res.status === 401 || res.status === 403;
    if (res.ok && !partial && generation === _generation) {
      const data = (await res.json()) as unknown;
      // Checked again after the body: the member may change while it reads.
      if (Array.isArray(data) && generation === _generation) {
        _publish(
          data
            .filter((d): d is LiveRun => !!d && typeof (d as LiveRun).threadId === "string")
            .map((d) => ({
              threadId: d.threadId,
              agentName: typeof d.agentName === "string" && d.agentName ? d.agentName : "unknown",
              title: d.title ?? null,
              startedAt: d.startedAt ?? null,
              state: d.state === "needs_input" ? ("needs_input" as const) : ("running" as const),
              askKind: typeof d.askKind === "string" ? d.askKind : null,
              ...(typeof d.live === "boolean" ? { live: d.live } : {}),
              ...(typeof d.runId === "string" && d.runId ? { runId: d.runId } : {}),
              ...(typeof d.parkedRunId === "string" && d.parkedRunId ? { parkedRunId: d.parkedRunId } : {}),
              ...(typeof d.messageId === "string" && d.messageId ? { messageId: d.messageId } : {}),
              lastStep: _step(d.lastStep),
            })),
        );
        complete = true;
      }
    }
  } catch {
    // Server unreachable — keep the last known list.
    _degradedAt = Date.now();
  } finally {
    _inflight = false;
    if (complete) _pollListeners.forEach((l) => l(startedAt));
    if (_refused) {
      _again = false;
      if (_timer) clearTimeout(_timer);
      _timer = null;
    } else if (_again) {
      // One more poll, but never back to back: a slow server under load
      // must not meet a chain of polls (CI hang of #1171).
      _again = false;
      _schedule(AGAIN_GAP_MS);
    } else {
      _schedule(pollIntervalMs());
    }
  }
}

/**
 * Poll now (owner report, 2026-10-19): a chat opened, a stream ended with no
 * terminal event, or the tab came back. A poll in flight runs one more after
 * it, so the answer is never older than the ask. Does nothing while no
 * surface subscribes.
 */
export function refreshLiveRuns(): void {
  void _poll();
}

/**
 * Hear each complete poll, with the time it STARTED. A list that does not
 * name a run says something only about runs older than its start, so the
 * run state (`lib/runStatus.ts`) needs that time, not the list alone. A
 * failed or partial poll is not heard. Returns the release.
 */
export function subscribeLiveRunsPolls(listener: (at: number) => void): () => void {
  _pollListeners.add(listener);
  return () => { _pollListeners.delete(listener); };
}

/**
 * Subscribe to the live-run list. The first subscriber starts the loop with
 * an immediate poll, and the last one to leave stops it.
 */
export function subscribeLiveRuns(listener: () => void): () => void {
  const first = _listeners.size === 0;
  _listeners.add(listener);
  if (first) {
    if (typeof document !== "undefined" && !_onVisibility) {
      // Back to a visible tab: poll now, not up to 30 s from now.
      _onVisibility = () => {
        if (!_hidden()) void _poll();
        else if (!_refused) _schedule(HIDDEN_MS);
      };
      document.addEventListener("visibilitychange", _onVisibility);
    }
    void _poll();
  }
  return () => {
    _listeners.delete(listener);
    if (_listeners.size === 0) {
      if (_timer) clearTimeout(_timer);
      _timer = null;
      if (_onVisibility && typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", _onVisibility);
      }
      _onVisibility = null;
    }
  };
}

// A new member on this browser starts with no runs, not the last member's.
onClear(() => {
  _generation += 1;
  if (_refused) {
    _refused = false;
    void _poll();
  }
  if (_runs === EMPTY) return;
  _key = "";
  _runs = EMPTY;
  _listeners.forEach((l) => l());
});

/**
 * The member generation. It goes up when the member changes, and the list
 * empties at the same moment. A reader that compares two lists (WS-51 S5,
 * `lib/runSignals.ts`) must not read that empty list as "every run ended".
 */
export function liveRunsGeneration(): number {
  return _generation;
}

/**
 * When a poll last failed or came back partial, epoch ms, or 0. A run that
 * leaves the list just after an outage was likely stopped by a restart, not
 * finished (WS-51 S5, `lib/runSignals.ts`).
 */
export function liveRunsDegradedAt(): number {
  return _degradedAt;
}

/** The last list the server returned. A stable reference while unchanged. */
export function getLiveRuns(): readonly LiveRun[] {
  return _runs;
}

/** The server snapshot for `useSyncExternalStore`: always empty. */
export function getServerLiveRuns(): readonly LiveRun[] {
  return EMPTY;
}

/** Tests only: forget every subscriber, timer and result. */
export function _resetLiveRunsForTests(): void {
  _listeners.clear();
  if (_timer) clearTimeout(_timer);
  _timer = null;
  _inflight = false;
  _again = false;
  _pollListeners.clear();
  _runs = EMPTY;
  _key = "";
  _stepWanters = 0;
  _degradedAt = 0;
  _refused = false;
  if (_onVisibility && typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", _onVisibility);
  }
  _onVisibility = null;
}
