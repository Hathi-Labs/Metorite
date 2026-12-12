/**
 * The chat's Stop asks the server to cancel the run, and says what happened
 * (UXD-4).
 *
 * Before this, Stop set the chat idle at once and swallowed a failed cancel.
 * The member read "stopped" while the run went on and could still write. Now
 * the chat waits for the server: an `ok` answer stops the run in the UI too,
 * and a failure leaves the run live and says why beside the Stop button. A
 * second Stop (or Esc) tries again.
 *
 * Fence: `src/lib/chatStop.test.ts`.
 */

import type { SessionStreamState } from "@/lib/chatStore";
import { productName } from "@/lib/brand";

/**
 * `cancelled` is the gateway's answer: true when a run was found and
 * stopped. An ok answer with no live run (it had ended) reads false.
 */
export type CancelOutcome = { ok: true; cancelled: boolean } | { ok: false; reason: string };

/** Why a cancel did not land, in words the member can act on. */
export function stopFailureText(status: number | undefined, body = ""): string {
  if (status === undefined) {
    return `Could not stop the run: ${productName()} could not be reached. Try again.`;
  }
  if (status === 403) {
    try {
      const detail = (JSON.parse(body) as { detail?: unknown }).detail;
      if (typeof detail === "string" && detail.trim()) return detail.trim();
    } catch {
      /* not JSON */
    }
    return "You cannot stop this run.";
  }
  if (status === 401) return "Your session ended. Sign in again, then stop the run.";
  return "Could not stop the run. Try again.";
}

/**
 * What in the chat asked for the cancel (task 6228). The gateway logs it on
 * `agent.cancel_request` from a closed list, and it changes nothing else.
 */
export type CancelSource = "stop_button" | "esc" | "edit";

/** The closed list of {@link CancelSource}. The cancel route passes only these. */
export const CANCEL_SOURCES: readonly CancelSource[] = ["stop_button", "esc", "edit"];

/** The source of a cancel body, or null when it is not on the list. */
export function cancelSourceOf(value: unknown): CancelSource | null {
  return typeof value === "string" && (CANCEL_SOURCES as readonly string[]).includes(value)
    ? (value as CancelSource)
    : null;
}

/** POST the cancel and read its answer. Never throws. */
export async function cancelRun(
  threadId: string,
  fetchFn: typeof fetch = fetch,
  source?: CancelSource,
): Promise<CancelOutcome> {
  let res: Response;
  try {
    res = await fetchFn("/api/agent/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(source ? { threadId, source } : { threadId }),
      keepalive: true,
    });
  } catch {
    return { ok: false, reason: stopFailureText(undefined) };
  }
  if (res.ok) {
    const body = await res.json().catch(() => null) as { cancelled?: unknown } | null;
    return { ok: true, cancelled: body?.cancelled === true };
  }
  const body = await res.text().catch(() => "");
  return { ok: false, reason: stopFailureText(res.status, body) };
}

// ── The session-state steps of a Stop ──────────────────────────────────────
// The hook (`useAgentChat.stopGeneration`) applies these in order. They are
// pure, so a test can hold each one.

/** Stop pressed: the button says it is working, and the run stays live. */
export function stopStarted(prev: SessionStreamState): SessionStreamState {
  return { ...prev, stopping: true, stopError: null };
}

/** The cancel failed: the run stays live, and the reason shows. */
export function stopFailed(prev: SessionStreamState, reason: string): SessionStreamState {
  return { ...prev, stopping: false, stopError: reason };
}

/** The server stopped the run: the chat goes idle. */
export function stopConfirmed(prev: SessionStreamState): SessionStreamState {
  return {
    ...prev,
    abortController: null,
    isLoading: false,
    recovering: false,
    runStatus: "idle",
    stopping: false,
    stopError: null,
    // A Stop asks for no follow-up, and a steer answer still on its way owes
    // none (`stopEpoch`). The server answers every tab "stopped".
    steerOwed: false,
    stopEpoch: (prev.stopEpoch ?? 0) + 1,
  };
}

// ── The line of a stopped reply (task 6228) ─────────────────────────────────
// A run that the member stopped before any answer text ends with one line.
// The server sends it into the run's stream, so a reload shows it
// (`orchestrator/run_end_line.py`). The Stop aborts this tab's stream when the
// server answers, so the line can miss this tab. Then the tab writes the same
// words into the empty reply. The line only counts the steps: the step header
// (`lib/toolSteps.ts`) already says what each step did. `stoppedLine` is the
// twin of `run_end_line.stopped_line`: change both together.

/** The lead of the line of a stopped reply. */
export const STOPPED = "Stopped.";

/**
 * The line of a stopped reply with no answer text: `Stopped.`, or
 * `Stopped after N steps.` A step counts once by its id. A step still running
 * does not count, as the server's fold keeps only ended steps.
 */
export function stoppedLine(
  toolEvents: readonly { id?: string; status?: string }[] | undefined,
): string {
  const seen = new Set<string>();
  let count = 0;
  for (const ev of toolEvents ?? []) {
    if (ev.status === "running") continue;
    const id = ev.id ?? "";
    if (id && seen.has(id)) continue;
    if (id) seen.add(id);
    count += 1;
  }
  if (count === 0) return STOPPED;
  return `Stopped after ${count} step${count === 1 ? "" : "s"}.`;
}

/** True when a reply holds no answer text, in its content or its segments. */
export function hasNoAnswerText(m: { content: string; segments?: { text: string }[] }): boolean {
  return !m.content.trim() && !(m.segments ?? []).some((s) => s.text.trim());
}

/**
 * The messages after a confirmed Stop. When the last message is a reply with
 * no answer text, it gets the line of {@link stoppedLine}. Else the same array.
 */
export function withStoppedLine<
  M extends {
    role: string;
    content: string;
    segments?: { text: string }[];
    toolEvents?: { id?: string; status?: string }[];
  },
>(messages: M[]): M[] {
  const last = messages[messages.length - 1];
  if (!last || last.role !== "assistant" || !hasNoAnswerText(last)) return messages;
  return [...messages.slice(0, -1), { ...last, content: stoppedLine(last.toolEvents) }];
}

// ── The line of a parked reply (task 6226) ──────────────────────────────────
// Where a late Approve goes on in the same reply (RESUME-2b, case A), the
// server sends no waiting line into the stream, and only the saved row holds
// it. So the tab shows the same words at a parked `done` of a reply with no
// answer text. The `run_resumed` frame of the continuation takes them away,
// so a resumed reply never shows them. Twin of `run_end_line.WAITING_LINE`.

/** The line of a parked reply with no answer text. */
export const WAITING_LINE = "Waiting for your OK on the card above.";

/** The reply at a parked end: the waiting line when it has no answer text. */
export function withWaitingLine<M extends { content: string; segments?: { text: string }[] }>(m: M): M {
  return hasNoAnswerText(m) ? { ...m, content: WAITING_LINE } : m;
}

/** The reply when its run goes on: no waiting line. Any other text stays. */
export function withoutWaitingLine<M extends { content: string }>(m: M): M {
  return m.content === WAITING_LINE ? { ...m, content: "" } : m;
}
