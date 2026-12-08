/**
 * Projects · Who answers for me — the rules of the panel (SW-121b, task 5038).
 *
 * Spec: `project-docs/specs/agent_coordination.md`, "The two surfaces".
 * The routes are `gateway/routes/projects/answer_stand_ins.py` (SW-121a).
 *
 * The server decides every rule: who may stand in, the cap of 5, who may end a
 * record, and the flag `AGENT_ANSWER_STAND_INS_ORGS`. This module reads the wire
 * defensively and words what the server sent. It computes no rule of its own.
 *
 * ⚠️ **The flag.** The same idiom as `questionsApi.list`: a 404 from the list
 * means the flag is off, and `list` returns `null`. The button, the panel and
 * the card action are then absent.
 *
 * ⚠️ **No bell text.** The bell of a create and a revoke is not built (task
 * 5456), so no line here says that a person was told.
 *
 * Fence: `answerStandIns.test.ts`.
 */
import type { SearchHit } from "@/components/ui/SearchPicker";

import { ProjectsApiError } from "./api";
import type { QuestionWhy } from "./agentQuestions";

/** The query value that opens the panel: `?app=questions&panel=stand-ins`. */
export const STAND_INS_PANEL = "stand-ins";

/** The width of Questions from which the panel docks: the 24rem panel and a list of the same width. */
export const STAND_INS_DOCK_MIN_PX = 760;

export const STAND_INS_COPY = {
  door: "Who answers for me",
  title: "Who answers for me",
  theirs: "They answer for you",
  yours: "You answer for",
  empty: "Only you can answer the questions that agents address to you.",
  add: "Add",
  addLabel: "Add a stand-in",
  pickerPlaceholder: "Find an admin",
  until: "Until (optional)",
  remove: "Remove",
  stop: "Stop",
  noRole: "No longer an admin. They cannot answer.",
  cap: "You can have at most 5. Remove one first.",
  readFailed: "Could not read who answers for you.",
  addFailed: "Could not add the stand-in.",
  endFailed: "Could not end it.",
  pastDay: "Pick a day that has not passed.",
  already: "This person already answers for you. Remove them first to change the end date.",
  confirmTitle: "Add a stand-in",
  confirmLabel: "Add stand-in",
  cardAction: "Let an admin answer for me",
  close: "Close",
  loading: "Loading who answers for you",
  added: "Stand-in added",
  removed: "Stand-in removed",
  stopped: "Stopped",
} as const;

/** One record of the wire. `holds_role` is on the giver's own rows only. */
export interface StandInRow {
  id: string;
  giver: string;
  stand_in: string;
  created_at: string | null;
  created_via: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  display_name: string;
  holds_role?: boolean;
}

export interface StandInsPage {
  mine: StandInRow[];
  for_others: StandInRow[];
}

function row(raw: unknown): StandInRow | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== "string" || typeof r.stand_in !== "string" || typeof r.giver !== "string") return null;
  const text = (v: unknown) => (typeof v === "string" ? v : null);
  return {
    id: r.id,
    giver: r.giver,
    stand_in: r.stand_in,
    created_at: text(r.created_at),
    created_via: text(r.created_via),
    expires_at: text(r.expires_at),
    revoked_at: text(r.revoked_at),
    display_name: typeof r.display_name === "string" && r.display_name ? r.display_name : r.stand_in,
    ...(typeof r.holds_role === "boolean" ? { holds_role: r.holds_role } : {}),
  };
}

function rows(raw: unknown): StandInRow[] {
  return Array.isArray(raw) ? raw.map(row).filter((r): r is StandInRow => r !== null) : [];
}

/** The list, or `null` when the body is not the shape of the route. */
export function parseStandIns(raw: unknown): StandInsPage | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  return { mine: rows(r.mine), for_others: rows(r.for_others) };
}

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });

function dayText(iso: string): string | null {
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : DAY.format(new Date(t));
}

export function sinceLine(createdAt: string | null): string {
  const day = createdAt ? dayText(createdAt) : null;
  return day ? `since ${day}` : "since an earlier day";
}

export function endLine(expiresAt: string | null): string {
  const day = expiresAt ? dayText(expiresAt) : null;
  return day ? `Until ${day}` : "No end date";
}

/** The line of a record whose stand-in lost the role. Null for each other record. */
export function roleLine(r: Pick<StandInRow, "holds_role">): string | null {
  return r.holds_role === false ? STAND_INS_COPY.noRole : null;
}

export function confirmBody(name: string): string {
  return `Let ${name} answer agent questions for you? Each answer shows both names.`;
}

/** The end of the chosen day, in the reader's zone, as an ISO time with a zone. */
export function untilToIso(day: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!m) return null;
  const at = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 23, 59, 59, 0);
  return Number.isNaN(at.getTime()) ? null : at.toISOString();
}

export type StandInVia = "settings" | "card";

/** The POST body. It names no giver and no organization: the session does. */
export function addBody(email: string, day: string, via: StandInVia) {
  return { stand_in: email.trim().toLowerCase(), expires_at: untilToIso(day), via };
}

/** The line under the picker for a failed add. */
export function addFailure(err: unknown): string {
  if (err instanceof ProjectsApiError) {
    const d = err.detail as { error?: unknown } | undefined;
    if (err.status === 409 && d && d.error === "stand_in_cap") return STAND_INS_COPY.cap;
    if (err.status === 422 && err.message) return err.message;
  }
  return STAND_INS_COPY.addFailed;
}

export function panelOpenFrom(panelParam: string | null): boolean {
  return panelParam === STAND_INS_PANEL;
}

/** The card action shows to the addressee only, and only with the flag on. */
export function cardActionShown(why: QuestionWhy | null | undefined, on: boolean): boolean {
  return on && why === "asked_you";
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/projects/${path}`, {
    ...init,
    headers: { ...(init?.body ? { "Content-Type": "application/json" } : {}) },
  });
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string"
          ? (detail as { message: string }).message
          : `The server answered ${res.status}.`;
    throw new ProjectsApiError(message, res.status, detail);
  }
  return body as T;
}

export const standInsApi = {
  /** `null` means the flag is OFF (404). A failed read throws, and is never an empty list. */
  list: async (): Promise<StandInsPage | null> => {
    try {
      const page = parseStandIns(await send<unknown>("answer-stand-ins"));
      if (!page) throw new ProjectsApiError("The list could not be read.", 200);
      return page;
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 404) return null;
      throw err;
    }
  },
  candidates: async (): Promise<SearchHit[]> => {
    const got = await send<{ rows?: { email?: unknown; display_name?: unknown }[] }>("answer-stand-ins/candidates");
    return (got.rows ?? [])
      .filter((r) => typeof r.email === "string")
      .map((r) => ({
        id: r.email as string,
        name: typeof r.display_name === "string" && r.display_name ? r.display_name : (r.email as string),
      }));
  },
  add: (email: string, day: string, via: StandInVia) =>
    send<unknown>("answer-stand-ins", { method: "POST", body: JSON.stringify(addBody(email, day, via)) }),
  remove: (id: string) => send<unknown>(`answer-stand-ins/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
