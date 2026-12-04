/**
 * The pure half of `/studio/settings` (WS-STU J7-UI, `ai_studio_rows/J7.md`).
 *
 * An admin sees who may write code in Studio, and changes that list and the
 * code switch of the org. This file holds the type of the setting, the check
 * of one writer, the next list for an add and a remove, the If-Match token and
 * the words of each failure. It draws nothing and it calls nothing.
 *
 * The server owns the rules (`gateway/studio/code_right.py` and
 * `routes/studio/code_settings.py`). The one D12 grammar is
 * `normalize_grant_subject` in `acb_auth/permissions.py`. This file checks the
 * same shape first, so a bad writer never costs a call. The server checks it
 * again, and the server answer is the one that counts.
 *
 * Words: a member reads each sentence. No sentence holds a raw server code or
 * a status number. The server's own `message` shows only for a 412 and a 422,
 * because the server writes plain text there.
 *
 * Fence: `codeRightModel.test.ts`.
 */

/** The most writers in the list: `MAX_WRITERS` in `gateway/studio/code_right.py`. */
export const MAX_WRITERS = 200;
/** The most characters of one writer: `MAX_SUBJECT_CHARS` in `routes/studio/code_settings.py`. */
export const MAX_WRITER_CHARS = 320;

/** The answer of `GET`, `PUT`, pause and resume. `changed` comes with a write only. */
export interface CodeSetting {
  writers: string[];
  paused: boolean;
  paused_at: string | null;
  paused_by: string | null;
  updated_by: string | null;
  updated_at: string | null;
  changed?: boolean;
}

const text = (v: unknown): string | null => (typeof v === "string" && v ? v : null);

/**
 * The setting in a server body, or null when the body is not one. A client
 * never guesses a list from a body of another shape, so a bad body is a fault.
 */
export function readSetting(body: unknown): CodeSetting | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (!Array.isArray(b.writers) || !b.writers.every((w) => typeof w === "string")) return null;
  if (typeof b.paused !== "boolean") return null;
  return {
    writers: [...(b.writers as string[])],
    paused: b.paused,
    paused_at: text(b.paused_at),
    paused_by: text(b.paused_by),
    updated_by: text(b.updated_by),
    updated_at: text(b.updated_at),
    ...(typeof b.changed === "boolean" ? { changed: b.changed } : {}),
  };
}

/** The sentence under the add field, or the folded writer to add. */
export type WriterCheck = { ok: true; writer: string } | { ok: false; message: string };

const EMAIL = /^[^@\s]+@[^@\s]+$/;

export const EMPTY_WRITER = "Type an email address or group:<slug>.";
export const ORG_WRITER = "Code never opens to the whole organization. Add a person or a group.";
export const NOT_A_WRITER = "That is not an email address or a group. Use name@company.com or group:<slug>.";
export const NO_GROUP_NAME = "A group needs a name after group:, as in group:design.";
export const TOO_LONG_WRITER = `A writer is at most ${MAX_WRITER_CHARS} characters.`;
export const TWIN_WRITER = "That writer is on the list already.";
export const FULL_LIST = `The list holds at most ${MAX_WRITERS} writers. Remove one first.`;

/**
 * Check one writer that the admin typed. It folds like the server: it trims
 * the text and lower-cases it. It refuses `org`, a text of another shape, a
 * text over 320 characters, a twin and a full list.
 */
export function checkWriter(raw: string, current: readonly string[]): WriterCheck {
  const value = (raw ?? "").trim().toLowerCase();
  if (!value) return { ok: false, message: EMPTY_WRITER };
  if (value === "org") return { ok: false, message: ORG_WRITER };
  // The length comes before the shape, so a long text gets the length words.
  const folded = value.startsWith("group:") ? `group:${value.slice("group:".length).trim()}` : value;
  if (folded.length > MAX_WRITER_CHARS) return { ok: false, message: TOO_LONG_WRITER };
  let writer: string;
  if (value.startsWith("group:")) {
    const slug = value.slice("group:".length).trim();
    if (!slug) return { ok: false, message: NO_GROUP_NAME };
    writer = `group:${slug}`;
  } else if (value.includes("@")) {
    if (!EMAIL.test(value)) return { ok: false, message: NOT_A_WRITER };
    writer = value;
  } else {
    return { ok: false, message: NOT_A_WRITER };
  }
  if (current.includes(writer)) return { ok: false, message: TWIN_WRITER };
  if (current.length >= MAX_WRITERS) return { ok: false, message: FULL_LIST };
  return { ok: true, writer };
}

/** The list that an add sends. The new writer goes last. */
export function listAfterAdd(current: readonly string[], writer: string): string[] {
  return current.includes(writer) ? [...current] : [...current, writer];
}

/** The list that a remove sends. */
export function listAfterRemove(current: readonly string[], writer: string): string[] {
  return current.filter((w) => w !== writer);
}

/**
 * The `If-Match` token of a read: the `updated_at` that the server answered,
 * unchanged. The server compares it as a time. A setting that was never
 * written has no time, so the token is null and the call sends no header.
 */
export function ifMatchOf(setting: Pick<CodeSetting, "updated_at"> | null): string | null {
  return setting?.updated_at ?? null;
}

/** A writer as a row shows it: a group by its slug, a person by its email. */
export function writerLabel(subject: string): { kind: "group" | "person"; name: string } {
  return subject.startsWith("group:")
    ? { kind: "group", name: subject.slice("group:".length) }
    : { kind: "person", name: subject };
}

// ── The words of each failure ───────────────────────────────────────────────

export type Operation = "read" | "write";

export const NO_RIGHT =
  "Only a holder of admin:access:manage changes who writes code. Ask an admin of your organization.";
export const NOT_AVAILABLE = "Code settings are not available for your organization.";
export const UNREADABLE_READ = "The server cannot read the code setting now. Try again in a few seconds.";
export const UNREADABLE_WRITE = "The server cannot save the code setting now. Nothing changed. Try again in a few seconds.";
export const BAD_TIME = "The page sent a time that the server cannot read. Load the list again, then make your change.";
export const TOO_LARGE = `The list is too large. A list holds at most ${MAX_WRITERS} writers.`;
export const NOT_ACCEPTED = "The server did not accept that writer. Use an email address or group:<slug>.";
export const STALE = "Another admin changed the list since you loaded it. The card now shows the current list.";
/** A 412 when the card has no current list to show. It never says that the list is current. */
export const STALE_UNKNOWN = "Another admin changed the list. Reload the page to see the current list.";
export const NO_ANSWER = "The server did not answer. Check your connection and try again.";
export const OTHER_FAILURE = "The request failed. Try again in a moment. If it fails again, ask an admin.";
export const BAD_ANSWER = "The server sent an answer that this page cannot read. Try again.";

/**
 * The server's own sentence, only from `detail.message`. A string `detail` and
 * the `code` field never come back, because a member never reads them.
 */
export function serverMessageOf(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (!detail || typeof detail !== "object") return null;
  const m = (detail as { message?: unknown }).message;
  return typeof m === "string" && m.trim() ? m.trim() : null;
}

/**
 * The sentence for a failed call. `status` 0 means the network failed. The
 * server `message` shows for a 412 and a 422 only. Any other status gets our
 * own words, whatever the body says. `listShown` is true when the card shows
 * the current list of the server. Only then do the 412 words say so.
 */
export function failureWords(
  status: number,
  message: string | null,
  op: Operation = "write",
  listShown = false,
): string {
  switch (status) {
    case 0:
      return NO_ANSWER;
    case 400:
      return BAD_TIME;
    case 403:
      return NO_RIGHT;
    case 404:
      return NOT_AVAILABLE;
    case 412:
      if (!listShown) return STALE_UNKNOWN;
      return message ? `${message} The card now shows the current list.` : STALE;
    case 413:
      return TOO_LARGE;
    case 422:
      return message ?? NOT_ACCEPTED;
    case 503:
      return op === "read" ? UNREADABLE_READ : UNREADABLE_WRITE;
    default:
      return OTHER_FAILURE;
  }
}

/** A refusal that leaves the card with no control: no right, or no Studio code settings. */
export function leavesNoControls(status: number): boolean {
  return status === 403 || status === 404;
}

// ── The lines of the card ───────────────────────────────────────────────────

/**
 * A time that a reader in India and a reader in the US read as the same day:
 * "2 Dec 2026, 14:05", in the zone of the browser.
 */
export function whenText(iso: string | null | undefined): string {
  if (!iso) return "an unknown time";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "an unknown time";
  return d.toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  });
}

export const EMPTY_LIST = "Nobody can write code yet. Add a person or a group.";
export const EMPTY_LIST_HINT = "Until then, code is off for every member. Each member still builds with blocks.";

/** The state of the switch, in words. */
export function switchLine(s: Pick<CodeSetting, "paused" | "paused_at" | "paused_by">): string {
  if (s.paused) {
    return `Code is paused since ${whenText(s.paused_at)} by ${s.paused_by ?? "an unknown admin"}.`;
  }
  return "Code is on for the people below.";
}

/** The label of the switch button: it names the act, not the state. */
export function switchLabel(paused: boolean): string {
  return paused ? "Resume code" : "Pause code for everyone";
}

/** The last change, or null when nobody wrote the setting yet. */
export function lastChangeLine(s: Pick<CodeSetting, "updated_by" | "updated_at">): string | null {
  if (!s.updated_at && !s.updated_by) return null;
  return `Last changed by ${s.updated_by ?? "an unknown admin"} at ${whenText(s.updated_at)}.`;
}
