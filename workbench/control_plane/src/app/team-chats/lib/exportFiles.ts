/**
 * The photos and files of a WhatsApp export (FILES-6b, `team_chats.md` §7.15.9).
 *
 * Who does what: an admin picks the zip that the phone made with "Include
 * media". The page sends the text of the chat first. The answer names the
 * messages that want a file. This module then sends one file at a time, and
 * says at the end how many came in and why the others did not.
 *
 * The zip never leaves the browser whole, and one file stands in memory at a
 * time. Nothing here writes to a store or a log, and no address holds a name.
 *
 * The end lines say only what the page knows. It knows what it sent and what
 * the server refused. It does NOT know why the server left a name out of its
 * list: the file can be here already, or its message can be too old. So the line
 * names both.
 */

import { withoutBidi } from "@/lib/bidi";
import {
  ZipGone,
  ZipIsZip64,
  ZipOverLimit,
  openBlobZip,
  type BlobZip,
  type BlobZipEntry,
} from "@/lib/zipRead";

import { TeamChatError, asTeamChatError, type WantedFile } from "./api";
import { MAX_ZIP_BYTES } from "./fileName";

/** `MAX_BYTES` of the gateway's `team_channels/files.py`. */
export const MAX_SENT_BYTES = 16 * 1024 * 1024;
/** `MAX_TEXT_BYTES` of the gateway's `team_channels/whatsapp_export.py`. */
export const MAX_TEXT_BYTES = 25 * 1024 * 1024;
const ZIP_LIMITS = { maxBytes: MAX_ZIP_BYTES, maxEntries: 20_000, maxListBytes: 8 * 1024 * 1024 };

// ── The zip ─────────────────────────────────────────────────────────────────

/** An export that is open. `text` is the chat alone, for the import. */
export interface OpenExport {
  text: File;
  /** Each file by its name, or null when two entries have that name. */
  files: ReadonlyMap<string, BlobZipEntry | null>;
  /** How many files the zip holds, apart from what never comes in. */
  count: number;
  read: BlobZip["read"];
}

/** The last part of a path. Nothing is written to a disk, so the rest does not count. */
const lastPart = (path: string) => path.slice(Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\")) + 1);

/** One form of a name. The server takes the direction marks out, and a phone can write another Unicode form. */
export function nameKey(name: string): string {
  return withoutBidi(name).replace(/\uFEFF/g, "").normalize("NFC").trim();
}

/** A sticker, a voice note and a contact card. The server asks for none of them. */
const NEVER = /\.(?:webp|opus|vcf)$/i;

/** The chat of the zip, as the server counts them: any `.txt` that is no file of a Mac. */
function chatOf(entries: readonly BlobZipEntry[], zipName: string): BlobZipEntry {
  const chats = entries.filter((e) => /\.txt$/i.test(lastPart(e.name)));
  if (chats.length === 0) throw new TeamChatError("zip_no_chat");
  if (chats.length === 1) return chats[0];
  // A person can share a `.txt` in the group too.
  const one = (found: BlobZipEntry[]) => (found.length === 1 ? found[0] : null);
  const base = nameKey(zipName).replace(/\.zip$/i, "").replace(/\s*\(\d+\)$/, "").toLowerCase();
  const chat =
    one(chats.filter((e) => lastPart(e.name).toLowerCase() === "_chat.txt")) ??
    one(chats.filter((e) => nameKey(lastPart(e.name)).replace(/\.txt$/i, "").toLowerCase() === base));
  if (chat === null) throw new TeamChatError("zip_many_chats");
  return chat;
}

function zipError(err: unknown): TeamChatError {
  if (err instanceof TeamChatError) return err;
  if (err instanceof ZipOverLimit) return new TeamChatError("too_large");
  if (err instanceof ZipIsZip64) return new TeamChatError("zip_format");
  if (err instanceof ZipGone) return new TeamChatError("zip_gone");
  return new TeamChatError("zip_bad");
}

const CHAT_REFUSED = {
  encrypted: "zip_encrypted",
  method: "zip_format",
  too_large: "too_large",
  lied: "zip_bad",
  damaged: "zip_bad",
} as const;

/** Open the zip, and read its chat. Throws a `TeamChatError` that has words. */
export async function openExport(file: File): Promise<OpenExport> {
  try {
    const zip = await openBlobZip(file, ZIP_LIMITS);
    const entries = zip.entries.filter(
      (e) => !/[\\/]$/.test(e.name) && !/^__MACOSX[\\/]/.test(e.name) && !lastPart(e.name).startsWith("._"),
    );
    const chat = chatOf(entries, file.name);
    const text = await zip.read(chat, MAX_TEXT_BYTES);
    if ("refused" in text) throw new TeamChatError(CHAT_REFUSED[text.refused]);
    const files = new Map<string, BlobZipEntry | null>();
    let count = 0;
    for (const entry of entries) {
      const key = nameKey(lastPart(entry.name));
      if (entry === chat || key === "" || NEVER.test(key)) continue;
      count += 1;
      files.set(key, files.has(key) ? null : entry);
    }
    // A name of our own: the server reads the text, and nothing of its name.
    return { text: new File([text as BlobPart], "chat.txt", { type: "text/plain" }), files, count, read: zip.read };
  } catch (err) {
    throw zipError(err);
  }
}

// ── The run ─────────────────────────────────────────────────────────────────

/** Why a run ended before its last file. */
export type Cause =
  | "stopped" | "org_full" | "daily_cap" | "store_failed" | "no_answer" | "offline"
  | "signed_out" | "not_allowed" | "no_chat" | "off" | "not_wanted" | "zip_gone";

export interface RunEnd {
  total: number;
  /** The server has them. */
  sent: number;
  /** Over 16 MB, so they did not go. */
  large: number;
  /** Not in the zip, or not readable in it. */
  missing: number;
  /** Two entries of the zip, or two messages, have the name. */
  gone: number;
  /** The server asked for them, and then did not take them. */
  refused: number;
  /** Each try failed, so the run went on without them. They are left. */
  aside: number;
  /** The files of the zip that nobody asked for, and the ones of `gone`. */
  others: number;
  /** The server has more wanted names than one list holds. */
  more: boolean;
  cause: Cause | null;
}

export interface RunStep {
  done: number;
  total: number;
  /** The next try waits. */
  waiting: boolean;
}

const FIRST_WAIT_MS = 2_000;
const LONGEST_WAIT_MS = 60_000;
/** Tries of one file with no answer, about 3 minutes, before the run puts it aside. */
export const LOST_TRIES = 8;
/** `store_failed` gets two more tries. Each one counts in the cap of the day. */
const STORE_TRIES = 3;
/** So many files put aside in a row end the run: then it is not the file. */
const ASIDE_IN_A_ROW = 2;
/** So many refusals in a row say that the list is old. */
const GONE_IN_A_ROW = 20;

const BUSY = new Set(["busy", "db_busy"]);
const ENDS: ReadonlySet<string> = new Set(["org_full", "daily_cap", "signed_out", "not_allowed", "no_chat", "off"]);

/** Wait, or stop the wait at once when the person stops the run. */
export function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve();
    const over = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", over);
      resolve();
    };
    const timer = setTimeout(over, ms);
    signal.addEventListener("abort", over);
  });
}

export interface RunOptions {
  open: OpenExport;
  /** The answer of the import, the newest message first. */
  wanted: readonly WantedFile[];
  more: boolean;
  send: (messageId: string, name: string, bytes: Uint8Array, signal: AbortSignal) => Promise<void>;
  onStep: (step: RunStep) => void;
  signal: AbortSignal;
  wait?: (ms: number, signal: AbortSignal) => Promise<void>;
}

type Outcome = "sent" | "large" | "missing" | "gone" | "refused";
/** What the last try of a file that the run puts aside said. */
type Failed = { failed: Cause };

/**
 * Send the wanted files, one at a time. It never throws. After an abort of
 * `signal`, no request goes out.
 */
export async function sendFiles(o: RunOptions): Promise<RunEnd> {
  const { open, wanted, signal, wait = pause } = o;
  const total = wanted.length;
  const at: Record<Outcome, number> = { sent: 0, large: 0, missing: 0, gone: 0, refused: 0 };
  let done = 0;
  /** The entries of the zip that a count names already. */
  let named = 0;
  let aside = 0;
  let refusedInARow = 0;
  let asideInARow = 0;
  let waitMs = FIRST_WAIT_MS;
  const step = (waiting: boolean) => {
    if (!signal.aborted) o.onStep({ done, total, waiting });
  };

  const asked = new Map<string, number>();
  for (const w of wanted) asked.set(nameKey(w.name), (asked.get(nameKey(w.name)) ?? 0) + 1);

  /** One file, until the server decides. A cause ends the whole run. */
  async function one(messageId: string, name: string, bytes: Uint8Array): Promise<Outcome | { cause: Cause } | Failed> {
    let lost = 0;
    let noAnswer = false;
    let failed = 0;
    for (;;) {
      if (signal.aborted) return { cause: "stopped" };
      try {
        await o.send(messageId, name, bytes, signal);
        waitMs = FIRST_WAIT_MS;
        return "sent";
      } catch (err) {
        if (signal.aborted) return { cause: "stopped" };
        const { code } = asTeamChatError(err);
        // A try with no answer can have worked. The message then wants no file.
        if (code === "no_file") return noAnswer ? "sent" : "refused";
        if (code === "too_large") return "large";
        if (ENDS.has(code)) return { cause: code as Cause };
        if (code === "store_failed") {
          failed += 1;
          if (failed === STORE_TRIES) return { failed: "store_failed" };
        } else if (BUSY.has(code)) {
          lost = 0;
        } else {
          noAnswer = true;
          lost += 1;
          if (lost === LOST_TRIES) return { failed: code === "offline" ? "offline" : "no_answer" };
        }
      }
      step(true);
      await wait(waitMs, signal);
      waitMs = Math.min(waitMs * 2, LONGEST_WAIT_MS);
      step(false);
    }
  }

  async function run(): Promise<Cause | null> {
    for (const { message_id, name } of wanted) {
      step(false);
      if (signal.aborted) return "stopped";
      const key = nameKey(name);
      const entry = open.files.get(key);
      let outcome: Outcome;
      if (entry === undefined) outcome = "missing";
      else if (entry === null || (asked.get(key) ?? 0) > 1) outcome = "gone";
      else {
        const bytes = await open.read(entry, MAX_SENT_BYTES, signal);
        if ("refused" in bytes) outcome = bytes.refused === "too_large" ? "large" : "missing";
        // The server refuses an empty file, and no try helps.
        else if (bytes.length === 0) outcome = "missing";
        else {
          const end = await one(message_id, name, bytes);
          if (typeof end === "object" && "cause" in end) return end.cause;
          if (typeof end === "object") {
            // One bad file must not stop the rest. Two in a row are not about a file.
            aside += 1;
            asideInARow += 1;
            if (asideInARow === ASIDE_IN_A_ROW) return end.failed;
            named += 1;
            done += 1;
            waitMs = FIRST_WAIT_MS;
            continue;
          }
          outcome = end;
          asideInARow = 0;
          refusedInARow = outcome === "refused" ? refusedInARow + 1 : 0;
        }
        named += 1;
      }
      at[outcome] += 1;
      done += 1;
      if (refusedInARow === GONE_IN_A_ROW) return "not_wanted";
    }
    return null;
  }

  let cause: Cause | null;
  try {
    cause = await run();
  } catch (err) {
    cause = signal.aborted ? "stopped" : err instanceof ZipGone ? "zip_gone" : "no_answer";
  }
  return { ...at, aside, total, more: o.more, cause, others: open.count - named };
}

// ── The words ───────────────────────────────────────────────────────────────

const files = (n: number) => `${n.toLocaleString()} ${n === 1 ? "file" : "files"}`;
const are = (n: number) => (n === 1 ? "is" : "are");

const CHECK_AGAIN = "Bring in the same file again to check.";

/** What happened, and what to do. The count of the files that are left stands between them. */
const CAUSES: Readonly<Record<Cause, readonly [what: string, next: string]>> = {
  stopped: ["You stopped it.", "Bring in the same file again to add the rest."],
  org_full: ["There is no more room for the files of your company.", "Ask support for more room."],
  daily_cap: ["Your company added many files today.", "Bring in the same file again tomorrow."],
  store_failed: ["We could not save the next file.", "Bring in the same file again later."],
  no_answer: ["We got no answer.", "Bring in the same file again later."],
  offline: ["The connection dropped.", "Check your internet, and bring in the same file again."],
  signed_out: ["You are signed out.", "Sign in, and bring in the same file again."],
  not_allowed: ["Only an admin can do this.", "Ask an admin in your company."],
  no_chat: ["You cannot open this group any more.", "Ask an admin in your company."],
  off: ["Team chats is not on for your company now.", ""],
  not_wanted: ["The server did not take these files.", CHECK_AGAIN],
  zip_gone: ["We cannot read the zip any more.", "Choose the file again to add the rest."],
};

/** "Files: 12 of 80". */
export function countLine(step: Pick<RunStep, "done" | "total">): string {
  return `Files: ${step.done.toLocaleString()} of ${step.total.toLocaleString()}`;
}

/** The count that a screen reader hears: the start, and then each quarter at most. */
export function spokenCount(step: Pick<RunStep, "done" | "total">): string {
  const quarter = Math.max(10, Math.ceil(step.total / 4));
  return countLine({ done: Math.floor(step.done / quarter) * quarter, total: step.total });
}

export const KEEP_OPEN = "Keep this window open. If you close it, the rest does not come in.";
/** The wait has more than one cause, such as another file or a lost line. So the words name none. */
export const WAITING = "Waiting to try again.";

/** What a run brought in, one line for each count, and the cause that ended it. */
export function endLines(end: RunEnd): string[] {
  const out: string[] = [];
  if (end.total === 0) out.push("No new photos or files came in.");
  else out.push(end.sent === 0 ? "No photos or files came in." : `${files(end.sent)} came in.`);
  if (end.large > 0) {
    out.push(`${files(end.large)} ${are(end.large)} over 16 MB, so we left ${end.large === 1 ? "it" : "them"} out.`);
  }
  if (end.missing > 0) {
    out.push(`${files(end.missing)} ${are(end.missing)} not in the zip, or we could not open ${end.missing === 1 ? "it" : "them"}.`);
  }
  // The server gives no reason: a flag that went off looks the same as a file that is here.
  if (end.refused > 0 && end.cause !== "not_wanted") {
    out.push(`The server did not take ${files(end.refused)}.${end.cause === null ? ` ${CHECK_AGAIN}` : ""}`);
  }
  // While files are left or wait, the rest of the zip can be theirs. So only the double names count then.
  const others = end.cause !== null || end.more ? end.gone : end.others;
  if (others > 0) {
    out.push(
      `${others.toLocaleString()} other ${others === 1 ? "file is" : "files are"} here already, or ` +
        `we cannot match ${others === 1 ? "it" : "them"} to a message that we keep.`,
    );
  }
  if (end.cause !== null) {
    const [what, next] = CAUSES[end.cause];
    const said = end.sent + end.large + end.missing + end.gone + (end.cause === "not_wanted" ? 0 : end.refused);
    const left = end.total - said;
    out.push([what, left > 0 ? `${files(left)} ${are(left)} left.` : "", next].filter(Boolean).join(" "));
    return out;
  }
  if (end.aside > 0) {
    out.push(`We could not finish ${files(end.aside)}. Bring in the same file again to try ${end.aside === 1 ? "it" : "them"} once more.`);
  }
  if (end.more) {
    out.push("More files wait. Bring in the same file again tomorrow.");
  }
  return out;
}

/** The answer named no file, because the admin does not read the group. */
export const NOT_A_READER_LINE =
  "The photos and files did not come in, because you are not on the list of people who can read this group.";
