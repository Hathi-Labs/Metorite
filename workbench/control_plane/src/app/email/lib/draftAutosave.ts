// WS-17 EM-G3c-2 — the files and the autosave of the three email composers
// (`project-docs/specs/email_app_master_plan.md` §12.3.3b, items 10 to 14).
// WS-17 EM-G3c-3 closes the known limits f3, f5, f7, f8, f9 and f12 of it
// (§12.3.3c, items 1 to 6).
//
// ComposePanel, the inline reply of EmailDetail and the DraftCard of
// ConversationView share each rule here. Vitest runs with no DOM in this
// package, so a rule inside a component has no fence. Each rule lives here
// once, and `draftAutosave.test.ts` holds it.
import type { ArtifactAttachmentRef, SendAttachment } from "./api";
import type { EmailAccount } from "./types";
import { onAccountLeave } from "@/lib/accountLeave";

// ── Item 10: the pick limit ─────────────────────────────────────────────

/**
 * The most bytes of files that one mail may carry from the composer.
 *
 * One limit for each provider (task 7265). Google and Outlook.com name 25 MB
 * for a mail, and Exchange Online takes 35 MB by default. In the mail, each
 * file is base64 in lines of 76 characters, about 1.37 times its bytes. So
 * 18,000,000 bytes make a mail of about 24.6 MB, which each of them takes. A
 * mail server of a company can have a lower limit. It then refuses the mail,
 * and the composer shows the reason and keeps the files.
 *
 * The Next proxy takes 100 MB (`experimental.proxyClientMaxBodySize`, task
 * 3811), and it gives a save and a send with files 120 seconds
 * (`api/email/[...path]/postTimeout.ts`).
 *
 * A workspace artifact is not in the count: the gateway reads its bytes, so
 * they never pass through the proxy.
 */
export const FILES_MAX_BYTES = 18_000_000;

/** The limit as the member reads it. */
export const FILES_MAX_LABEL = `${FILES_MAX_BYTES / 1_000_000} MB`;

/** The reason that a composer gives when it refuses a pick. */
export const FILES_TOO_LARGE = `Files can be ${FILES_MAX_LABEL} in all, at most.`;

/** The bytes that a base64 text with no `data:` prefix decodes to. */
export function base64Bytes(b64: string): number {
  const n = b64.length;
  if (n === 0) return 0;
  const pad = b64.endsWith("==") ? 2 : b64.endsWith("=") ? 1 : 0;
  return Math.floor((n * 3) / 4) - pad;
}

/** The bytes of the files of one pick. */
const pickBytes = (picked: readonly { size: number }[]) =>
  picked.reduce((sum, f) => sum + f.size, 0);

/**
 * The reason to refuse a pick, or null to take it.
 *
 * `held` are the files that the mail holds already, as base64. `picked` are
 * the new files, with their size in bytes. `readingBytes` are the bytes of
 * the picks that the composer still reads, which `held` does not show yet
 * (EM-G3c-3 item 5, EM-G3c-2-f3). A pick that makes the sum pass
 * {@link FILES_MAX_BYTES} is refused whole, as `projects/lib/importFlow.ts`
 * refuses an import that is too large.
 */
export function pickProblem(
  held: readonly { contentB64: string }[],
  picked: readonly { size: number }[],
  readingBytes = 0,
): string | null {
  const heldBytes = held.reduce((sum, f) => sum + base64Bytes(f.contentB64), 0);
  return heldBytes + readingBytes + pickBytes(picked) > FILES_MAX_BYTES ? FILES_TOO_LARGE : null;
}

/**
 * Count a pick as read, until its files join the mail (EM-G3c-3 item 5).
 *
 * It adds the bytes of `picked` to `counter`, and it gives the release. The
 * composer calls the release in a `finally`, after it adds the files, so a
 * read that fails frees its bytes too. A second call of the release does
 * nothing. No session resets the counter: a read of an old reply still ends.
 */
export function holdPick(
  counter: { current: number },
  picked: readonly { size: number }[],
): () => void {
  const bytes = pickBytes(picked);
  counter.current += bytes;
  let held = true;
  return () => {
    if (!held) return;
    held = false;
    counter.current -= bytes;
  };
}

// ── Task 4965: a mailbox whose draft holds no file ─────────────────────

/**
 * True when a send with files must skip the draft.
 *
 * An IMAP draft holds no file, and the IMAP draft send mails the stored text
 * only. So the gateway refuses a draft save with a file there, and a composer
 * sends the files with `POST /email/send`.
 */
export function sendsFilesDirect(
  provider: EmailAccount["provider"] | undefined,
  fileCount: number,
): boolean {
  return provider === "imap" && fileCount > 0;
}

// ── Task 4965: each file goes on a draft once ──────────────────────────

/** The identity of a picked file, for the set of files already on the draft. */
const attKeys = new WeakMap<SendAttachment, string>();
export function attKey(a: SendAttachment): string {
  const known = attKeys.get(a);
  if (known) return known;
  // FNV-1a over the content, so two files of one name and one size differ.
  let h = 0x811c9dc5;
  for (let i = 0; i < a.contentB64.length; i++) {
    h ^= a.contentB64.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  const key = `${a.filename}:${a.contentB64.length}:${h.toString(16)}`;
  attKeys.set(a, key);
  return key;
}

const artKey = (a: ArtifactAttachmentRef) => `${a.agent ?? ""}:${a.path}`;

/** The files that the saves of one composer session put on one draft. */
export interface DraftFiles {
  draftId: string;
  session: number;
  keys: ReadonlySet<string>;
  /** The files of a save with no good answer yet (task 7413). A save that
   *  worked empties the set. */
  tried: ReadonlySet<string>;
  /** The page saw a file on the draft before the first of those saves. */
  heldBefore: boolean;
  /** The composer did not make the draft. Here it counts only while a `tried`
   *  file is unsure (task 7413). {@link replaceNeedsWord} covers the others. */
  continued?: boolean;
}

/** The draft that a save writes. `id` is null for a new draft. */
export interface DraftTarget {
  id: string | null;
  session: number;
}

/** The record, when it is of this draft and this session. */
export const recordOf = (record: DraftFiles | null, draft: DraftTarget) =>
  record && record.draftId === draft.id && record.session === draft.session ? record : null;

/**
 * The records that outlive their composer (task 7413), one for each draft with
 * an unsure file. A DraftCard or a new composer of that draft reads its record.
 *
 * The key is the mailbox and the draft. A record holds the keys of files
 * ({@link attKey}: the name, the size and a hash), never the content of a file
 * or the text of a mail. It lives in memory, so a load of the page ends it.
 */
const unsureDrafts = new Map<string, DraftFiles>();
const unsureKey = (accountId: string, draftId: string) => JSON.stringify([accountId, draftId]);
onAccountLeave(() => {
  unsureDrafts.clear();
  continuedDrafts.clear();
  toldDrafts.clear();
});

/** The `tried` files with no good answer yet. */
const unsureOf = (r: DraftFiles) => [...r.tried].filter((key) => !r.keys.has(key));

/** Keep `record` for its draft, or end the entry when it has no unsure file. */
function keepUnsure(accountId: string, draftId: string, record: DraftFiles | null) {
  const key = unsureKey(accountId, draftId);
  if (record && unsureOf(record).length > 0) unsureDrafts.set(key, record);
  else unsureDrafts.delete(key);
}

/** True while the draft has an entry with an unsure file. `api.sendDraft` asks
 *  it before each send. */
export const draftIsUnsure = (accountId: string, draftId: string) =>
  unsureDrafts.has(unsureKey(accountId, draftId));

/** The draft went out, or it is deleted. A delete names the row id only. */
export function forgetUnsure(draftId: string, accountId?: string) {
  if (accountId !== undefined) unsureDrafts.delete(unsureKey(accountId, draftId));
  else for (const [key, r] of unsureDrafts) if (r.draftId === draftId) unsureDrafts.delete(key);
}

/**
 * The record of this composer, joined with the entry of an earlier composer of
 * the draft (task 7413). Each composer asks it before {@link filesForSave}.
 *
 * A composer with no record of its own does not replace the draft. The send
 * stops instead, until a save works.
 */
export function withUnsure(
  record: DraftFiles | null,
  accountId: string,
  draft: DraftTarget,
): DraftFiles | null {
  const kept = draft.id === null ? undefined : unsureDrafts.get(unsureKey(accountId, draft.id));
  if (!kept) return record;
  const held = recordOf(record, draft);
  return {
    draftId: kept.draftId,
    session: draft.session,
    keys: held?.keys ?? new Set<string>(),
    tried: new Set([...(held?.tried ?? []), ...unsureOf(kept)]),
    heldBefore: (held ?? kept).heldBefore,
    continued: held ? held.continued : true,
  };
}

/**
 * The files that the save before a send puts on the draft.
 *
 * A provider ADDS the files of each save. So after a save that worked and a
 * send that failed, the next save sends only the files that the draft does not
 * hold. An autosave sends no file, so it does not change the record.
 *
 * The next save sends each `tried` file of the composer again (task 7413).
 *
 * No save can take a file off a draft. When the member removed a file that the
 * record names, `removed` says what the composer does:
 * - `replace`: write a new draft with each file of `freshAtt` and `freshArt`,
 *   and delete the old draft after the send. The composer asks
 *   {@link replaceNeedsWord} first.
 * - `refuse`: keep the old draft. The page saw another file on it, or a save
 *   failed on a continued draft. The send stops with
 *   {@link DRAFT_HOLDS_REMOVED_FILE}.
 */
export function filesForSave(
  record: DraftFiles | null,
  draft: DraftTarget,
  attachments: readonly SendAttachment[],
  artifacts: readonly ArtifactAttachmentRef[],
): { freshAtt: SendAttachment[]; freshArt: ArtifactAttachmentRef[]; removed: "no" | "replace" | "refuse" } {
  const held = recordOf(record, draft);
  const now = new Set([...attachments.map(attKey), ...artifacts.map(artKey)]);
  if (held && [...held.keys, ...held.tried].some((key) => !now.has(key))) {
    return {
      freshAtt: [...attachments],
      freshArt: [...artifacts],
      removed: held.heldBefore || (held.continued && unsureOf(held).length > 0) ? "refuse" : "replace",
    };
  }
  return {
    freshAtt: attachments.filter((a) => !held?.keys.has(attKey(a))),
    freshArt: artifacts.filter((a) => !held?.keys.has(artKey(a))),
    removed: "no",
  };
}

/**
 * The record just before the save before a send (task 7413).
 *
 * The composer records the files BEFORE it awaits the save. A new draft has no
 * id yet. When its save fails, the composer never sends that draft, so there is
 * nothing to record.
 *
 * The record also goes in the store of the page, for a composer that opens the
 * draft later. `draftHadFile` is {@link draftHoldsFile}, and `continued` is
 * {@link continuesDraft}.
 */
export function filesTried(
  record: DraftFiles | null,
  draft: DraftTarget,
  attachments: readonly SendAttachment[],
  artifacts: readonly ArtifactAttachmentRef[],
  draftHadFile: boolean,
  accountId: string,
  continued = false,
): DraftFiles | null {
  const held = recordOf(record, draft);
  const tried = new Set([...attachments.map(attKey), ...artifacts.map(artKey)]);
  if (draft.id === null || (!held && tried.size === 0)) return record;
  const next = {
    draftId: draft.id,
    session: draft.session,
    keys: held?.keys ?? new Set<string>(),
    tried,
    heldBefore: held ? held.heldBefore : draftHadFile,
    continued: continued || held?.continued,
  };
  keepUnsure(accountId, draft.id, next);
  return next;
}

/**
 * True when the answer of a failed draft save proves that it wrote no file.
 *
 * - 422, each provider: `PUT /email/drafts` answers it only before it calls
 *   the provider. A file reference that does not resolve is the common one.
 * - 413, Gmail only: a Gmail save is one write of the whole mail. The gateway
 *   refuses the size before it, or Google refuses that one write whole.
 *
 * Each other answer proves nothing. Outlook takes one file at a time.
 */
export function nothingLanded(provider: EmailAccount["provider"] | undefined, err: unknown): boolean {
  const status = errorStatus(err);
  return status === 422 || (status === 413 && provider === "gmail");
}

/**
 * The record after a save that failed (task 7413). It is `before`, the record
 * of before {@link filesTried}, when the save wrote no file. So the member can
 * take a file out and send. Else `now` stays. It stays too when it is not
 * `tried`, because a newer session wrote it. The store of the page follows the
 * same rule for its own entry, because the composer can be closed by now.
 */
export function filesAfterFailure(
  now: DraftFiles | null,
  tried: DraftFiles | null,
  before: DraftFiles | null,
  provider: EmailAccount["provider"] | undefined,
  err: unknown,
  accountId: string,
): DraftFiles | null {
  if (!nothingLanded(provider, err)) return now;
  if (tried && unsureDrafts.get(unsureKey(accountId, tried.draftId)) === tried) {
    keepUnsure(accountId, tried.draftId, recordOf(before, { id: tried.draftId, session: tried.session }));
  }
  return now === tried ? before : now;
}

/**
 * The record after a save that worked: the draft holds each file of the
 * composer. `draftHadFile` is {@link draftHoldsFile} before this save. It counts
 * only for the first save that worked, because the flag then shows the files of
 * the composer too. After that save no file is unsure. A slow
 * save of an ended session never replaces the record of a newer one.
 */
export function filesSaved(
  record: DraftFiles | null,
  saved: { id: string; session: number },
  attachments: readonly SendAttachment[],
  artifacts: readonly ArtifactAttachmentRef[],
  draftHadFile: boolean,
  accountId: string,
): DraftFiles | null {
  const keys = new Set([...attachments.map(attKey), ...artifacts.map(artKey)]);
  // The save stored these files, so they are sure for each composer.
  const kept = unsureDrafts.get(unsureKey(accountId, saved.id));
  if (kept) keepUnsure(accountId, saved.id, { ...kept, keys: new Set([...kept.keys, ...keys]) });
  if (record && record.session > saved.session) return record;
  const held = recordOf(record, saved);
  if (!held && keys.size === 0) return record;
  return {
    draftId: saved.id,
    session: saved.session,
    keys,
    tried: new Set(),
    heldBefore: held ? held.heldBefore || (held.keys.size === 0 && draftHadFile) : draftHadFile,
    continued: held?.continued,
  };
}

/** The words of a send that stops on a `refuse`. */
export const DRAFT_HOLDS_REMOVED_FILE =
  "The draft can still hold a file that you removed. Add the file again, or copy your text, discard this draft and start a new one.";

/** The words of the line about the stored files of a draft. */
export const DRAFT_HAS_FILES =
  "This draft already has files attached, and they will be sent with it. To leave one out, discard this draft and start a new one.";

// ── Task 7413: one stop before a continued draft gives way to a new one ─

/** The words of that stop. */
export const DRAFT_MAY_HOLD_FILES =
  "This draft may have files that are not shown here. They will not be sent. Press Send again to send without them.";

/**
 * The drafts that a reply of this page continued. The two sets hold draft ids
 * only, for the life of the page.
 */
const continuedDrafts = new Set<string>();
/** The ones whose stop the member saw, with the time of the last stop. */
const toldDrafts = new Map<string, number>();
/** The time to read the words. A double click or a held key is faster. */
export const STOP_READ_MS = 1_500;

/** A reply continues this draft. `startReply` of EmailDetail is the one caller. */
export const noteContinued = (draftId: string) => void continuedDrafts.add(draftId);

/** The continued drafts of a stale list, for the pop-out. */
export const continuedOf = (stale: readonly string[]) => stale.filter((id) => continuedDrafts.has(id));

/**
 * True when a Send must stop with {@link DRAFT_MAY_HOLD_FILES}. `leaving` is
 * the draft that a removal replaces, and each draft that a change of From left.
 * It stops once for each continued draft. A draft that a composer made, and
 * that no reply continued, never stops it.
 *
 * `press.at` is the time of the press, before each wait of the send. A press in
 * the {@link STOP_READ_MS} after a stop stops again, and the time starts again,
 * so a held key never sends. `press.shown` is false when the composer is not on
 * screen any more. The send then stops, and the draft does not count as told.
 */
export function replaceNeedsWord(
  leaving: readonly (string | null)[],
  press: { at: number; shown: boolean },
): boolean {
  const untold = leaving.filter((id): id is string =>
    id !== null && continuedDrafts.has(id)
    && !(press.at - (toldDrafts.get(id) ?? Infinity) >= STOP_READ_MS));
  if (press.shown) for (const id of untold) toldDrafts.set(id, Date.now());
  return untold.length > 0;
}

/** The draft that a Send would replace now, or null. A composer asks it at the
 *  press, so the stop shows before the send waits for a running save. */
export function draftToReplace(
  record: DraftFiles | null,
  accountId: string,
  draft: DraftTarget,
  attachments: readonly SendAttachment[],
  artifacts: readonly ArtifactAttachmentRef[],
): string | null {
  const plan = filesForSave(withUnsure(record, accountId, draft), draft, attachments, artifacts);
  return plan.removed === "replace" ? draft.id : null;
}

/** The words of a stop whose composer is not on screen any more. */
export const SEND_STOPPED_UNSEEN =
  "Your mail was not sent. Its draft may have files that were not shown. Open the draft to check.";

/**
 * Take the stale drafts that can go now off `stale`, and give them.
 *
 * Before the send, a continued draft stays on the list. After the send (`sent`),
 * each draft goes. The list changes in place, so a save that holds the same list
 * cannot delete a draft twice.
 */
export function takeStale(stale: string[], sent: boolean): string[] {
  const all = stale.splice(0);
  if (!sent) stale.push(...continuedOf(all));
  return all.filter((id) => !stale.includes(id));
}

/** What the page knows of the stored files of a draft. */
export interface StoredFiles {
  /** The row id of that draft. */
  id?: string;
  hasAttachments: boolean;
  attachments?: readonly { filename: string }[];
}

/**
 * True when the page knows of a stored file on the draft, for the line, for
 * {@link filesTried} and for {@link filesSaved}.
 *
 * `flag` is `hasAttachments` of the last save, or of the draft at open. `row` is
 * the continued draft, which a refresh can change. Its flag counts only while
 * the composer still writes that draft.
 */
export const draftHoldsFile = (draftId: string | null, flag: boolean, row: StoredFiles | null) =>
  flag || (row !== null && row.id === draftId && row.hasAttachments);

/** True while the composer writes the draft that it continues.
 *  {@link filesTried} keeps this. */
export const continuesDraft = (draftId: string | null, row: StoredFiles | null) =>
  row !== null && row.id === draftId;

/** The file names that the chips of a composer show. */
export const listedFileNames = (
  attachments: readonly SendAttachment[], artifacts: readonly ArtifactAttachmentRef[],
) => [
  ...attachments.map((a) => a.filename),
  ...artifacts.map((a) => a.name || a.path.split("/").pop() || a.path),
];

/**
 * The names of the stored files that a composer must tell about, or null for
 * no line (task 7413). The list is empty when the page holds no names.
 *
 * `draft` is null when the composer continues no draft. `hadFile` is
 * `hasAttachments` of the draft before the first save of files by this composer,
 * and null before that save. A file that the composer saved shows as a chip
 * (`listed`), so it alone makes no line. An IMAP send carries no file of
 * the draft.
 */
export function storedFilesToTell(
  draft: StoredFiles | null,
  provider: EmailAccount["provider"] | undefined,
  hadFile: boolean | null,
  listed: readonly string[],
): string[] | null {
  if (!draft?.hasAttachments || provider === "imap" || hadFile === false) return null;
  const names = (draft.attachments ?? []).map((a) => a.filename);
  return hadFile === null ? names : names.filter((name) => !listed.includes(name));
}

/** What a pop-out tells the full composer of the draft that it hands over.
 *  After a save of its own files only, the chips show each file. */
export function storedForPopOut(
  draft: StoredFiles | null, hadFile: boolean | null, listed: readonly string[],
): StoredFiles | undefined {
  if (!draft || hadFile === false) return undefined;
  const names = storedFilesToTell(draft, undefined, hadFile, listed) ?? [];
  return { id: draft.id, hasAttachments: draft.hasAttachments, attachments: names.map((filename) => ({ filename })) };
}

// ── Item 12: the wait ───────────────────────────────────────────────────

/** The wait after the last edit, for each draft but one. */
export const AUTOSAVE_WAIT_MS = 1_200;

/**
 * The wait after the last edit for a Gmail draft that holds a file.
 *
 * Each Gmail update reads each file of the draft and sends it again
 * (EM-G3a-f7). One autosave of a draft with a 5 MB file sent 9.44 MB up and
 * took 6.99 MB down, so an autosave after each pause of 1.2 seconds cost too
 * much. An Outlook update does not send the files again, so it keeps 1.2 s.
 */
export const GMAIL_FILES_WAIT_MS = 10_000;

/**
 * The wait of the next autosave.
 *
 * `draftHoldsFile` is `hasAttachments` of the draft row. ConversationView
 * reads it from the draft that it shows. ComposePanel and EmailDetail read it
 * from the row that the last save returned. The gateway keeps the flag true
 * after a save with files (`drafting.py`, sticky).
 */
export function autosaveWait(
  provider: EmailAccount["provider"] | undefined,
  draftHoldsFile: boolean,
): number {
  return provider === "gmail" && draftHoldsFile ? GMAIL_FILES_WAIT_MS : AUTOSAVE_WAIT_MS;
}

// ── Item 13: a failed save shows ───────────────────────────────────────

/** The state of the autosave, as each composer draws it. */
export type DraftStatus = "idle" | "saving" | "saved" | "not-saved" | "too-large";

/** The HTTP status that `gatewayFetch` puts on its error, or undefined. */
export function errorStatus(err: unknown): number | undefined {
  if (typeof err !== "object" || err === null) return undefined;
  const status = (err as { status?: unknown }).status;
  return typeof status === "number" ? status : undefined;
}

/**
 * The state after a save that failed. A 413 is "too-large", and each other
 * error is "not-saved". It reads the status code only, never the text.
 */
export function failedSaveStatus(err: unknown): "not-saved" | "too-large" {
  return errorStatus(err) === 413 ? "too-large" : "not-saved";
}

/** The words of a failed save, or null when the save did not fail. */
export function saveFailureText(status: DraftStatus): string | null {
  if (status === "too-large") return "Too large to save";
  if (status === "not-saved") return "Not saved";
  return null;
}

// ── Item 14: a failed send shows ───────────────────────────────────────

/**
 * The words of a failed send.
 *
 * `gatewayFetch` puts the `detail` of the gateway in the message. So a 413
 * shows "This mail is too large to send.", and the 502 of EM-T9 names the
 * file that it could not attach.
 */
export function sendFailureText(err: unknown): string {
  if (typeof err === "object" && err !== null) {
    const message = (err as { message?: unknown }).message;
    if (typeof message === "string" && message) return message;
  }
  return "Failed to send";
}

// ── Item 11: the flush ─────────────────────────────────────────────────

/** The timer calls of {@link createAutosave}. A test passes its own. */
export interface AutosaveTimers {
  set: (fire: () => void, ms: number) => unknown;
  clear: (handle: unknown) => void;
}

const BROWSER_TIMERS: AutosaveTimers = {
  set: (fire, ms) => setTimeout(fire, ms),
  clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
};

/**
 * One pending autosave of a composer.
 *
 * Before EM-G3c-2, the cleanup of each autosave effect cleared its timer. So
 * a close, a switch to another mail and an unmount each lost the last edit.
 * The cleanup now calls `hold`, which stops the timer and keeps the save.
 * A close, a switch and an unmount call `flush`, which runs it at once.
 *
 * One save runs at a time (review round 1). A save that the timer or a flush
 * starts while the save before it runs waits until that save settles. So a
 * flush during the first save of a draft cannot make a second draft, and the
 * newer text lands last.
 *
 * A send, a discard and a pop-out end the draft of the composer, so they call
 * `drain` (review round 2). A close and a switch keep the draft, so they call
 * `flush`, and a save that waits still runs there.
 *
 * Each save carries the session of its composer (EM-G3c-3 item 1). A drain
 * drops only the saves of its own session. So the save of a reply that the
 * member closed still runs when a new reply sends. The DraftCard has one
 * draft for each card, so it passes session 0.
 */
export interface Autosave {
  /**
   * Start the wait again for `run`, a save of `session`. The pending save of
   * before is dropped.
   */
  schedule(run: () => unknown, waitMs: number, session?: number): void;
  /** Stop the timer, and keep the pending save for a flush. */
  hold(): void;
  /**
   * Start the pending save: at once when no save runs, else when the save
   * that runs settles. With no pending save, do nothing.
   */
  flush(): void;
  /**
   * Drop the pending save: nothing to save, or a switch after its flush. A
   * save that started, or that waits for the save before it, still runs.
   */
  cancel(): void;
  /**
   * Drop each save of `session` that did not start: the pending save, and
   * each save that waits for the save before it. A pending save of another
   * session starts, as on a flush, and a save of another session that waits
   * still runs (EM-G3c-3 item 1, EM-G3c-2-f7). The promise settles when the
   * end of the chain settles. It gives true when the drain dropped a save of
   * `session`.
   *
   * A send, a discard and a pop-out await it before they read the draft id.
   * So a save that runs gives its draft id first, and no older text lands
   * after the send (review round 2). A save scheduled after the drain runs.
   */
  drain(session?: number): Promise<boolean>;
  /**
   * Put `promise` at the head of the chain. Each save, and each drain, that
   * comes after waits until it settles (EM-G3c-3 item 6). A pop-out opens the
   * full composer at once and gives it the draft of the reply later.
   *
   * `apply` gets the value of `promise` in the order of the chain: after each
   * save before it settled, and before each save after it starts (review
   * round 1). A save of an older session cannot settle after it.
   */
  after<T>(promise: Promise<T>, apply?: (value: T) => void): void;
  /** True while a save waits for its timer or for a flush. */
  readonly pending: boolean;
}

const ignore = () => undefined;

export function createAutosave(timers: AutosaveTimers = BROWSER_TIMERS): Autosave {
  let run: (() => unknown) | null = null;
  let runSession = 0;
  let handle: unknown = null;
  // The last save that started or waits to start, until it settles.
  let last: Promise<void> | null = null;
  // One token for each save that waits for the save before it, with the
  // session of that save. A drain deletes the tokens of its session, and a
  // save whose token is gone does not start.
  const waiting = new Map<object, number>();
  const stop = () => {
    if (handle !== null) timers.clear(handle);
    handle = null;
  };
  /** Run one save. The save shows its own failure, so the chain ignores it. */
  const start = (next: () => unknown): Promise<void> => {
    try {
      return Promise.resolve(next()).then(ignore, ignore);
    } catch {
      return Promise.resolve();
    }
  };
  /** Make `mine` the end of the chain, until it settles. */
  const chain = (mine: Promise<void>) => {
    last = mine;
    void mine.then(() => {
      if (last === mine) last = null;
    });
  };
  const fire = () => {
    const next = run;
    const session = runSession;
    run = null;
    stop();
    if (!next) return;
    // With no save that runs, the save starts now and reads the state of now:
    // a switch flushes before it clears the draft id. Else it waits.
    if (last) {
      const token = {};
      waiting.set(token, session);
      chain(last.then(() => (waiting.delete(token) ? start(next) : undefined)));
    } else {
      chain(start(next));
    }
  };
  return {
    schedule(next, waitMs, session = 0) {
      stop();
      run = next;
      runSession = session;
      handle = timers.set(fire, waitMs);
    },
    hold: stop,
    flush: fire,
    cancel() {
      stop();
      run = null;
    },
    drain(session = 0) {
      let dropped = false;
      if (run !== null && runSession === session) {
        stop();
        run = null;
        dropped = true;
      } else {
        // A pending save of another session keeps its edit: it starts now.
        fire();
      }
      for (const [token, owner] of waiting) {
        if (owner !== session) continue;
        waiting.delete(token);
        dropped = true;
      }
      // A dropped save settles at once after the save before it, so the end
      // of the chain settles when each save that still runs has settled.
      return (last ?? Promise.resolve()).then(() => dropped);
    },
    after(promise, apply) {
      // The hand-over can fail, and each save after it still runs.
      chain((last ?? Promise.resolve()).then(() => promise).then(apply ?? ignore).then(ignore, ignore));
    },
    get pending() {
      return run !== null;
    },
  };
}

/**
 * What a pop-out gives the full composer when the drain of the reply settles
 * (EM-G3c-3 item 6): the draft of the reply, and its `hasAttachments`. With
 * no `draftId`, the composer makes its own draft.
 */
export interface DraftHandOver {
  draftId?: string;
  draftHasFile?: boolean;
  /** The files that the reply put, or tried to put, on that draft (task 7413). */
  files?: DraftFiles;
  /** The continued drafts that a change of From in the reply left (task 7413). */
  left?: string[];
}

/** The draft that the last autosave of a composer saved, and its session. */
export interface SavedDraft {
  session: number;
  from: string;
  id: string;
}

/**
 * The record of the last save, after a save that gave `next` (EM-G3c-3
 * review round 1).
 *
 * Sessions only go up, so a record of an older session never replaces the
 * record of a newer one. Else a slow save of an ended session wrote over the
 * draft that a pop-out handed over, and the next save of the new session made
 * a second draft. Each write of `lastSaveRef` goes through it.
 */
export function recordSave(prev: SavedDraft | null, next: SavedDraft): SavedDraft {
  return prev && prev.session > next.session ? prev : next;
}

/**
 * The draft that an autosave updates, or null to create one. A composer asks
 * it when the save runs, after the save before it settled (review round 1).
 *
 * A save of the live session updates the draft of the composer. A switch or
 * a new reply can end the session before a flushed save runs. That save
 * updates the draft that its own session saved last, in the same mailbox.
 * It never reads the draft of the new session.
 */
export function draftToUpdate(
  save: { session: number; from: string },
  live: { session: number; draftId: string | null },
  last: SavedDraft | null,
): string | null {
  if (save.session === live.session) return live.draftId;
  return last && last.session === save.session && last.from === save.from ? last.id : null;
}

/**
 * The drafts that a discard deletes: each draft of its session, in each
 * mailbox (EM-G3c-3 item 3, EM-G3c-2-f12).
 *
 * That is the draft of the composer while the session lives, the draft that
 * the session saved last, and each stale draft, with no id twice. The last
 * save counts in any mailbox. A change of From during the first save leaves
 * that draft in the old mailbox, and a discard that read the From of now did
 * not find it. The discard reads `session` and `stale` before its drain, and
 * it asks after the drain.
 */
export function draftsToDiscard(
  session: number,
  live: { session: number; draftId: string | null },
  last: SavedDraft | null,
  stale: readonly string[],
): string[] {
  const ids: string[] = [];
  const add = (id: string | null) => {
    if (id && !ids.includes(id)) ids.push(id);
  };
  if (live.session === session) add(live.draftId);
  if (last && last.session === session) add(last.id);
  for (const id of stale) add(id);
  return ids;
}

/** What a composer records when a send starts. */
export interface SendPress {
  session: number;
  from: string;
  draftId: string | null;
  /** The list of the session, not a copy: a change of From adds to it. */
  stale: readonly string[];
  /** The From that the member picked last, before the start or after it. */
  picked?: string;
  /** The member discarded the mail since the start. */
  discarded?: boolean;
}

/** True while the From of a send is the one that it started with. */
export function sameFrom(press: SendPress): boolean {
  return (press.picked ?? press.from) === press.from;
}

/** The words of a send that stopped. */
export const NOTHING_SENT = "Nothing was sent.";

/** A send keeps the draft of its session. */
export function draftToSend(
  press: SendPress,
  now: { session: number; draftId: string | null },
  last: SavedDraft | null,
): { changed: boolean; draftId: string | null } {
  const ended = now.session !== press.session;
  const saved = last && last.session === press.session && last.from === press.from
    && !press.stale.includes(last.id) ? last.id : null;
  const own = ended ? saved ?? press.draftId : now.draftId;
  const taken = ended && own !== null && own === now.draftId;
  const moved = !sameFrom(press)
    || (press.draftId !== null && press.stale.includes(press.draftId));
  return {
    changed: moved || Boolean(press.discarded) || (taken && press.draftId !== null),
    draftId: taken ? null : moved ? own ?? press.draftId : own,
  };
}

/**
 * The draft of the old mailbox that a save of an ended session makes stale,
 * or null (EM-G3c-3 item 4, EM-G3c-2-f5).
 *
 * The member changes the From while the first save runs, and then switches to
 * another mail. That save ends after its session ended, so no list holds its
 * draft. The next save of the session makes a draft in the new mailbox. Then
 * the draft that the session saved last is in another mailbox, and it goes.
 * The composer asks before it writes `lastSaveRef`.
 */
export function supersededDraft(
  save: { session: number; from: string },
  last: SavedDraft | null,
  savedId: string,
): string | null {
  return last && last.session === save.session && last.from !== save.from && last.id !== savedId
    ? last.id
    : null;
}

/**
 * The drafts that the inline reply of the reading pane holds (owner report,
 * 2026-10-14). The autosave writes the reply to a provider draft, and the
 * thread refetch then brings that draft back as a row. Without this record
 * the thread drew it as a DraftCard above the open composer, so the member
 * saw one reply in two boxes.
 *
 * `own` holds each draft that the open reply saved. `gone` holds each draft
 * that a send or a discard ended, so a refetch that comes before the
 * provider delete cannot show it again. The record lives in React state, so
 * the hide applies in the same render that gets the row. A ref would not
 * make a render.
 */
export interface ComposerDrafts {
  own: readonly string[];
  gone: readonly string[];
}

/** The record of a new mail: no draft is held. */
export const NO_COMPOSER_DRAFTS: ComposerDrafts = { own: [], gone: [] };

/** The record after a save of the open reply gave `id`. */
export function ownDraft(s: ComposerDrafts, id: string): ComposerDrafts {
  return s.own.includes(id) ? s : { ...s, own: [...s.own, id] };
}

/** The record of a new reply. Its drafts start empty, and an earlier reply
 *  that the member closed keeps its draft, which the thread shows again. */
export function newReplyDrafts(s: ComposerDrafts): ComposerDrafts {
  return s.own.length === 0 ? s : { ...s, own: [] };
}

/** The record after the drafts in `ids` ended: a send or a discard of an
 *  earlier reply. Each one leaves `own` and joins `gone`. Each other draft of
 *  the open reply stays its own, so the thread still hides it only while the
 *  reply is open. */
export function markGone(s: ComposerDrafts, ids: readonly string[]): ComposerDrafts {
  if (ids.length === 0) return s;
  const gone = [...s.gone];
  for (const id of ids) if (!gone.includes(id)) gone.push(id);
  return { own: s.own.filter((id) => !ids.includes(id)), gone };
}

/** The record after a send or a discard ended the reply. Each of its drafts,
 *  and each id in `also`, stays hidden until the member opens another mail. */
export function retireDrafts(s: ComposerDrafts, also: readonly string[] = []): ComposerDrafts {
  return markGone(s, [...s.own, ...also]);
}

/**
 * The record after a send of the inline reply settled (review round 1, P2).
 * `live` is true when the reply that sent is still the open reply. Then each
 * draft of it ends. Else the member opened another reply during the send,
 * and only the draft that went out ends. The new reply keeps its own drafts,
 * so the only copy of its text never hides.
 */
export function draftsAfterSend(
  s: ComposerDrafts, sent: readonly string[], live: boolean,
): ComposerDrafts {
  return live ? retireDrafts(s, sent) : markGone(s, sent);
}

/** What the thread hides besides `gone`. The full composer edits a draft
 *  too, after a pop-out or a New (review round 1, P1). */
export interface DraftEditors {
  /** The inline reply of the reading pane is open. */
  replyOpen: boolean;
  /** The full composer is open. */
  composeOpen: boolean;
  /** The draft that the full composer saved or took over, or null. */
  composeDraftId: string | null;
  /** The drafts that a send holds now. */
  sendingDraftIds?: readonly string[];
}

/**
 * The thread as the reading pane draws it. While the inline reply is open,
 * it owns its drafts, so the thread drops them. A pop-out hands those drafts
 * to the full composer, so they stay hidden while it is open, and so does the
 * draft that the full composer saved. Once both close and keep the draft,
 * the draft shows again as a DraftCard. Each other draft shows, and so does
 * each message that is not a draft. `isDraft` is the draft test of the
 * conversation view (`isDraftEmail`), so the two agree.
 */
export function threadWithoutComposerDrafts<T extends { id: string }>(
  messages: readonly T[],
  drafts: ComposerDrafts,
  editors: DraftEditors,
  isDraft: (m: T) => boolean,
): T[] {
  const hidden = new Set([...drafts.gone, ...(editors.sendingDraftIds ?? [])]);
  if (editors.replyOpen || editors.composeOpen) for (const id of drafts.own) hidden.add(id);
  if (editors.composeOpen && editors.composeDraftId) hidden.add(editors.composeDraftId);
  if (hidden.size === 0) return [...messages];
  return messages.filter((m) => !(hidden.has(m.id) && isDraft(m)));
}

/**
 * True when draft `a` is newer than draft `b`: the later `receivedAt`, then
 * the larger id. That is the order of `_THREAD_DRAFT_SQL` on the gateway.
 */
export function newerDraft(
  a: { id: string; receivedAt: string | null },
  b: { id: string; receivedAt: string | null },
): boolean {
  // A draft with no date (DIG-3) parses to NaN, so it is the oldest.
  // Map NaN first: NaN !== NaN, so two undated drafts must still reach the id.
  const pa = Date.parse(a.receivedAt ?? "");
  const pb = Date.parse(b.receivedAt ?? "");
  const ta = Number.isNaN(pa) ? -Infinity : pa;
  const tb = Number.isNaN(pb) ? -Infinity : pb;
  if (ta !== tb) return ta > tb;
  return a.id.toLowerCase() > b.id.toLowerCase();
}

/**
 * The draft of the conversation that a new reply continues, or null (owner
 * directive, 2026-10-22). A reply drafted in the chat lands in Drafts as the
 * newest draft of the conversation. Reply in the reading pane then opens
 * THAT draft, so the member finishes and sends it, and no second draft starts.
 *
 * It is the newest draft of the thread (`newerDraft`) that no send or
 * discard ended (`gone`). Each save of a draft moves its `received_at`
 * (`_upsert_local_draft`), so the gateway and this pane pick the draft that
 * was saved last. A forward never continues a reply draft, so the caller
 * asks only for Reply and Reply all.
 */
/** A forward prefix: English and the common localised ones (review P2). */
const FORWARD_SUBJECT = /^\s*(fwd?|fw|wg|tr|rv|enc|doorst|vs|pd)\s*:/i;

/** A draft subject that reads as a forward, never a reply to continue. */
export function isForwardSubject(subject: string | null | undefined): boolean {
  return FORWARD_SUBJECT.test(subject ?? "");
}

export function draftToContinue<T extends { id: string; receivedAt: string | null }>(
  thread: readonly T[] | null,
  gone: readonly string[],
  isDraft: (m: T) => boolean,
): T | null {
  let best: T | null = null;
  for (const m of thread ?? []) {
    if (!isDraft(m) || gone.includes(m.id)) continue;
    if (!best || newerDraft(m, best)) best = m;
  }
  return best;
}

/**
 * The editable text and the quote of a continued draft. The inline reply
 * saves its text and then the quote, so a draft that it saved ends with the
 * same quote. That quote comes off, and the reply shows it apart again. A
 * draft from the chat holds no quote, so its whole body is the text, and the
 * quote stays empty: each save then keeps the body as the draft held it.
 */
export function continuedBody(body: string, quote: string): { text: string; quote: string } {
  const tail = quote ? `\n\n${quote}` : "";
  if (tail && body.endsWith(tail)) return { text: body.slice(0, -tail.length), quote };
  return { text: body, quote: "" };
}
