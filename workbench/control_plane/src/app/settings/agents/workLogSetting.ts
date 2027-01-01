/**
 * The switch of the work log of agent sessions: the pure half (SRV-5d, task
 * 7396).
 *
 * Spec: `project-docs/specs/metorite_forge.md` §23.5 C and F. The gateway holds
 * each rule (`routes/admin/agent_work_log.py`). It answers 404 while the flag
 * is off, 403 without `admin:access:manage`, and 409 while it cannot delete
 * old lines.
 */

import { productName } from "@/lib/brand";

export const WORK_LOG_URL = "/api/admin/agent-work-log";
export const WORK_LOG_KEY = "admin/agent-work-log";
export const WORK_LOG_DAYS = [1, 3, 7, 14, 30] as const;

export interface WorkLogSetting {
  /** The choice of the admin. */
  on: boolean;
  /** False while the log does not run, also when `on` is true. */
  works: boolean;
  /** Why it cannot run, in the words of the server. */
  why: string | null;
  days: number;
}

export type WorkLogRead = { kind: "off" } | { kind: "ok"; setting: WorkLogSetting };

export const ADMIN_COPY = {
  title: "Work log of AI agents",
  what: "An agent on a connected machine sends what it said, and one line for each step. A person who can open the task reads it on the task card.",
  switch: "Work log",
  days: "Keep lines for",
  dayWords: (n: number) => (n === 1 ? "1 day" : `${n} days`),
  off: "Off stops new lines and hides the log. Old lines are still deleted after their days. On again shows the lines that are left.",
  loadFailed: "The work log setting did not load.",
  saveFailed: "The work log setting was not saved. Try again.",
  saving: "Saving\u2026",
  saved: "Saved.",
  tryAgain: "Try again",
} as const;

/** §23.5 C: the promise on the admin screen, word for word. */
export function workLogPromise(): string {
  return `${productName()} hides known forms of secrets. It cannot know each secret, and the agent can repeat a part of a file in its own words.`;
}

function isSetting(value: unknown): value is WorkLogSetting {
  const v = value as Partial<WorkLogSetting> | null;
  return !!v && typeof v.on === "boolean" && typeof v.works === "boolean" && typeof v.days === "number";
}

/** "off" draws no card: the flag is off, or this person cannot change it. */
export function workLogReadOf(status: number, body: unknown): WorkLogRead {
  if (status === 404 || status === 403) return { kind: "off" };
  if (status < 200 || status >= 300 || !isSetting(body)) throw new Error(ADMIN_COPY.loadFailed);
  return { kind: "ok", setting: body };
}

export async function readWorkLogSetting(): Promise<WorkLogRead> {
  const res = await fetch(WORK_LOG_URL, { cache: "no-store" });
  return workLogReadOf(res.status, await res.json().catch(() => null));
}

export type WorkLogSave = { ok: true; setting: WorkLogSetting } | { ok: false; why: string };

/** One PUT with the whole value. A refusal gives the words of the server. */
export async function saveWorkLogSetting(on: boolean, days: number): Promise<WorkLogSave> {
  try {
    const res = await fetch(WORK_LOG_URL, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on, days }),
    });
    const body = (await res.json().catch(() => null)) as unknown;
    if (res.ok && isSetting(body)) return { ok: true, setting: body };
    const detail = (body as { detail?: unknown } | null)?.detail;
    return { ok: false, why: typeof detail === "string" && detail ? detail : ADMIN_COPY.saveFailed };
  } catch {
    return { ok: false, why: ADMIN_COPY.saveFailed };
  }
}
