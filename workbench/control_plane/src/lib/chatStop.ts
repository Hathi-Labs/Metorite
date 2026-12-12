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

export type CancelOutcome = { ok: true } | { ok: false; reason: string };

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
  if (res.ok) return { ok: true };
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
// A run that the member stopped before any answer text ends with one line of
// what it did so far. The server sends it into the run's stream, so a reload
// shows it (`orchestrator/run_end_line.py`). The Stop aborts this tab's
// stream when the server answers, so the line can miss this tab. Then the
// tab writes the same words into the empty reply. `stoppedLine` is the twin
// of `run_end_line.stopped_line`: change both together.

type ToolKind = "mail" | "web" | "page" | "other";
const MAIL_WRITES = ["send", "draft", "reply", "forward", "delete", "move", "archive"];

/** The kind of a tool by its name. The twin of `run_end_line.tool_kind`. */
export function toolKind(name: string): ToolKind {
  const n = (name || "").toLowerCase();
  if (n.includes("web_search") || n.includes("search_web")) return "web";
  if (n.includes("fetch_page") || n.includes("fetch_url") || n.includes("open_page")) return "page";
  if ((n.includes("mail") || n.includes("inbox")) && !MAIL_WRITES.some((w) => n.includes(w))) return "mail";
  return "other";
}

function phrase(kind: ToolKind, count: number, afterNamed: boolean): string {
  if (kind === "mail") return count === 1 ? "read 1 email" : `read ${count} emails`;
  if (kind === "web") return count === 1 ? "searched the web" : `searched the web ${count} times`;
  if (kind === "page") return count === 1 ? "opened a page" : `opened ${count} pages`;
  const other = afterNamed ? "other " : "";
  return count === 1 ? `ran 1 ${other}step` : `ran ${count} ${other}steps`;
}

/** The lead of the line of a stopped reply. */
export const STOPPED = "Stopped.";

/**
 * The line of a stopped reply with no answer text: `Stopped.`, and the steps
 * that ended, counted by kind. A step still running does not count, as the
 * server's fold keeps only ended steps.
 */
export function stoppedLine(
  toolEvents: readonly { id?: string; name?: string; status?: string }[] | undefined,
): string {
  const counts = new Map<ToolKind, number>();
  const seen = new Set<string>();
  for (const ev of toolEvents ?? []) {
    if (ev.status === "running") continue;
    const id = ev.id ?? "";
    if (id && seen.has(id)) continue;
    if (id) seen.add(id);
    const kind = toolKind(ev.name ?? "");
    counts.set(kind, (counts.get(kind) ?? 0) + 1);
  }
  if (counts.size === 0) return STOPPED;
  const named = [...counts.keys()].filter((k) => k !== "other");
  const parts = named.map((k) => phrase(k, counts.get(k) ?? 0, false));
  if (counts.has("other")) parts.push(phrase("other", counts.get("other") ?? 0, named.length > 0));
  return `${STOPPED} So far: ${parts.join(", ")}.`;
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
    toolEvents?: { id?: string; name?: string; status?: string }[];
  },
>(messages: M[]): M[] {
  const last = messages[messages.length - 1];
  if (!last || last.role !== "assistant" || last.content.trim()) return messages;
  if ((last.segments ?? []).some((s) => s.text.trim())) return messages;
  return [...messages.slice(0, -1), { ...last, content: stoppedLine(last.toolEvents) }];
}
