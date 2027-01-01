// ── "Is the box connected?" for the Connect a box dialog (BOX-ON-1, task 4779) ─
//
// Spec: `project-docs/specs/external_agent_access.md` §10.9, "The served connect
// script". Runbook: `docs/box_connect.md`.
//
// ⚠️ THE ONE PLACE WITH A TIMER. The component files of the Connect a box dialog
// hold no timer, and `BoxConnect.test.tsx` and `boxSeen.test.ts` fence that. The
// poll of this file is the only one. The panel calls `watchBoxSeen` through
// `components/BoxSeen.tsx`.
//
// What the server records. The edge stamps `agent_connection.last_used_at` of
// a box after each MCP request with a live box token (`agent_edge/bearer.py`
// step 5, `agent_tokens.touch_box_use`). A new box row starts with
// `last_used_at` NULL, so the first call sets it at once. After that the stamp
// moves at most once a minute. The stamp is not an agent run. The script of
// BOX-ON-0 ends with `claude mcp list`, which connects with the token, so the
// stamp usually moves when the script succeeds. A rotation keeps the row and its
// old stamp, so a rotation reads "moved past the stamp that the first poll saw".
// A call with the OLD token moves it too. The panel says so.
//
// What this module reads. The member's own list, `GET /api/agent-access/connections`
// (`listMine`), the list that the page already loads. It finds the row of the
// `connection_id` that the mint or the rotate answered, and it reads
// `last_used_at`. It adds no route and no server field.
//
// The rules, each with a test in `boxSeen.test.ts`:
//
// 1. A slow poll: one request each `BOX_SEEN_EVERY_MS`.
// 2. It gives up after `BOX_SEEN_GIVE_UP_MS` and says so.
// 3. One request at a time: the next timer starts after the answer.
// 4. No request while the tab is hidden. The tick only waits.
// 5. It stops at the first "connected" answer.
// 6. `stop()` ends it for good. The panel calls it when it unmounts.
// 7. A failed request never throws and never shows its message. A 401, a 403
//    and a flag-off answer (404) stop the poll with a plain line.
// 8. ⚠️ The token is not an input here. The request holds no token, in no URL
//    and no header, and nothing logs. The watcher gets the `connection_id` only.

import { AgentsError, listMine, type AgentConnection } from "./agents";

export const BOX_SEEN_EVERY_MS = 5_000;
export const BOX_SEEN_GIVE_UP_MS = 10 * 60_000;

/** What the panel shows. `stopped` is a refused check, `timeout` is the 10 minutes. */
export type BoxSeenState = "waiting" | "connected" | "timeout" | "stopped";

export const BOX_WAITING_TEXT = "Waiting for the box...";
export const BOX_CONNECTED_TEXT = "Connected, seen just now";
export const BOX_CONNECTED_NOTE = "The box called the server with its token.";
/**
 * A rotation that keeps the old token for 24 hours (a plain Rotate). The old
 * token on the box moves the stamp too, so the data shows "a call", and not
 * "a call with the new token". The words claim only that.
 */
export const BOX_KEEP_TEXT = "The box called the server";
export const BOX_KEEP_NOTE =
  "This call can come from the old token, which works for up to 24 hours. " +
  "The new token is in use after you run the connect command again.";
/** Rotate now: the server revoked the old token at once, so a call is the new token. */
export const BOX_NOW_NOTE = "The old token stopped at once, so this call used the new token.";
export const BOX_TIMEOUT_TEXT =
  "Still waiting. You can close this dialog. The box shows in the list when it connects.";
export const BOX_STOPPED_TEXT =
  "The check stopped. You can close this dialog. The box shows in the list when it connects.";

/** True when `last` is a stamp later than `baseline`. A `null` baseline means "no stamp yet". */
export function stampMoved(last: string | null | undefined, baseline: string | null): boolean {
  if (!last) return false;
  const t = Date.parse(last);
  if (Number.isNaN(t)) return false;
  if (baseline === null) return true;
  const b = Date.parse(baseline);
  return Number.isNaN(b) ? true : t > b;
}

export interface WatchBoxSeenOptions {
  /** The id that the mint or the rotate answered. A secret never goes here. */
  connectionId: string;
  /** A rotation: the row has a stamp already, so the first poll sets the reference. */
  rotate: boolean;
  onState: (state: BoxSeenState) => void;
  /**
   * FORGE-8d-1. What "connected" means for this caller, from the row of
   * `connectionId`. With it, the stamp `last_used_at` proves nothing. Absent:
   * the stamp decides, as before.
   */
  isSeen?: (row: AgentConnection) => boolean;
  /**
   * FORGE-8f. Each read of the row that does not end the poll. The caller can
   * show a step between. `null`: the row was there, and two reads in a row do
   * not have it, so a person revoked it. The poll then ends as `stopped`. One
   * read proves nothing: a damaged answer reads as an empty list (task 7041).
   */
  onRow?: (row: AgentConnection | null) => void;
  /** The list of the member's connections, or `null` when agent access is off. */
  fetchRows?: () => Promise<AgentConnection[] | null>;
  /** True while the tab is hidden. */
  isHidden?: () => boolean;
  everyMs?: number;
  giveUpMs?: number;
  now?: () => number;
}

/** The status of a refused request, from the error that `listMine` throws. */
function refusedStatus(err: unknown): number | null {
  return err instanceof AgentsError ? err.status : null;
}

/**
 * Start the poll. The first read runs at once. It returns `stop`. After `stop`,
 * or after a final state, no request starts and `onState` is not called.
 */
export function watchBoxSeen(opts: WatchBoxSeenOptions): () => void {
  const {
    connectionId,
    rotate,
    onState,
    isSeen,
    onRow,
    fetchRows = listMine,
    isHidden = () => typeof document !== "undefined" && document.visibilityState === "hidden",
    everyMs = BOX_SEEN_EVERY_MS,
    giveUpMs = BOX_SEEN_GIVE_UP_MS,
    now = Date.now,
  } = opts;
  const started = now();
  let ended = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  // `undefined`: the reference is not known yet (a rotation before its first read).
  let baseline: string | null | undefined = rotate ? undefined : null;
  let first = true;
  // The newest look made no request, because the tab was hidden.
  let missed = false;
  let hadRow = false;
  let misses = 0;
  let extra = false;

  const finish = (state: BoxSeenState): void => {
    if (ended) return;
    ended = true;
    if (timer !== undefined) clearTimeout(timer);
    onState(state);
  };

  const schedule = (): void => {
    if (ended) return;
    timer = setTimeout(() => void tick(), everyMs);
  };

  async function tick(): Promise<void> {
    if (ended) return;
    const late = !first && now() - started >= giveUpMs;
    // One last read for a tab that was hidden: the member works on the machine then, and it can be there now.
    // One more read too when the newest one had no row: two in a row say "revoked", and not "timeout".
    if (late && !missed && !extra && misses === 0) return finish("timeout");
    // The first read always runs: a rotation needs its reference.
    missed = !first && !late && isHidden();
    if (missed) return schedule();
    first = false;
    try {
      const rows = await fetchRows();
      if (ended) return;
      if (rows === null) return finish("stopped");
      const row = rows.find((r) => r.id === connectionId);
      if (row && isSeen) {
        hadRow = true;
        misses = 0;
        if (isSeen(row)) return finish("connected");
        onRow?.(row);
      } else if (isSeen && hadRow) {
        misses += 1;
        if (misses >= 2) {
          onRow?.(null);
          return finish("stopped");
        }
      } else if (row) {
        const last = row.last_used_at ?? null;
        if (baseline === undefined) baseline = last;
        else if (stampMoved(last, baseline)) return finish("connected");
      }
    } catch (err) {
      if (ended) return;
      const status = refusedStatus(err);
      if (status === 401 || status === 403) return finish("stopped");
      // Any other fault (network, 5xx) is silent. The next tick tries again.
    }
    if (late) {
      if (misses === 0 || extra) return finish("timeout");
      extra = true;
    }
    schedule();
  }

  void tick();
  return () => {
    ended = true;
    if (timer !== undefined) clearTimeout(timer);
  };
}
