/**
 * The photos and files of a group on the page (FILES-4a, `team_chats.md`
 * §7.15.8): what a file shows, its words, and the ONE loader of the bytes.
 *
 * Privacy: the bytes live in the memory of the loader only. It goes with its
 * group, and it keeps no name. Nothing here writes to a store or a log.
 */

import { readableSize } from "@/app/projects/lib/preview";
import { withoutBidi } from "@/lib/bidi";

import {
  asTeamChatError,
  closesGroup,
  isAbort,
  readFileBytes,
  type ChatFile,
  type ChatMessage,
  type FilePage,
  type ListedFile,
} from "./api";
import { NO_NAME } from "./thread";
import { dayKey, dayLine, shortDate, timeOf } from "./words";

// ── What a file shows ───────────────────────────────────────────────────────

/** The types that show as a picture. The gateway sends each other image as a download. */
const PICTURES = new Set(["image/png", "image/jpeg", "image/gif", "image/webp"]);

const KINDS = {
  image: { word: "Photo", icon: "Image" },
  video: { word: "Video", icon: "Video" },
  audio: { word: "Audio", icon: "Music" },
  document: { word: "File", icon: "FileText" },
} as const;

/** The end of a name that we make, for the common types of WhatsApp. */
const ENDS: Readonly<Record<string, string>> = {
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/gif": ".gif",
  "image/webp": ".webp",
  "image/heic": ".heic",
  "video/mp4": ".mp4",
  "audio/mpeg": ".mp3",
  "audio/mp4": ".m4a",
  "audio/ogg": ".ogg",
  "application/pdf": ".pdf",
};

const LOST: Readonly<Record<string, string>> = {
  too_large: "This file is too large to keep here. Open it in WhatsApp.",
  org_full: "There was no room to keep this file. Open it in WhatsApp.",
  failed: "This file did not arrive. Open it in WhatsApp.",
};

/** What a message shows of its file. `lost` is a line with no button. */
export type FileView =
  | { how: "picture" | "tab" | "download"; name: string; icon: string; size: string | null }
  | { how: "lost"; name: string; words: string };

/** What a file shows of its message. */
export type FileOf = Pick<ChatMessage, "media_name" | "sender" | "sent_at">;

/** The name that the sender gave, with no mark that turns its direction. */
function givenName(m: Pick<ChatMessage, "media_name">): string {
  return withoutBidi(m.media_name ?? "").trim();
}

export function fileView(m: Pick<ChatMessage, "media_name">, file: ChatFile): FileView {
  if (file.state !== "stored") {
    // The name helps the person to find the file in WhatsApp.
    return { how: "lost", name: givenName(m), words: LOST[file.state] ?? LOST.failed };
  }
  const { icon } = KINDS[file.kind ?? "document"] ?? KINDS.document;
  return {
    // The stored type decides, and never the name.
    how: PICTURES.has(file.mime ?? "") ? "picture" : file.mime === "application/pdf" ? "tab" : "download",
    name: fileLabel(m, file),
    icon,
    size: readableSize(file.size),
  };
}

/** A file in one line of words, such as a search result: its name, or what it is. */
export function fileLabel(m: Pick<ChatMessage, "media_name">, file: ChatFile): string {
  return givenName(m) || (KINDS[file.kind ?? "document"] ?? KINDS.document).word;
}

/** The name of the file on the disk of the person. */
export function saveName(m: Pick<ChatMessage, "media_name">, file: ChatFile): string {
  const { word } = KINDS[file.kind ?? "document"] ?? KINDS.document;
  return givenName(m) || `${word}${ENDS[file.mime ?? ""] ?? ""}`;
}

/** "Arun, 9 Dec, 4:12 pm". A part that is not known does not show. */
export function fromLine(m: Pick<ChatMessage, "sender" | "sent_at">): string {
  const day = shortDate(m.sent_at);
  return [m.sender || NO_NAME, ...(day ? [day, timeOf(m.sent_at)] : [])].join(", ");
}

// ── The list of the files ───────────────────────────────────────────────────

/** The filters of the tab "Files". Each one is one `kind` of the route. */
export const FILTERS = [
  { id: "all", label: "All", kind: null },
  { id: "image", label: "Photos", kind: "image" },
  { id: "document", label: "Documents", kind: "document" },
  { id: "video", label: "Video", kind: "video" },
  { id: "audio", label: "Audio", kind: "audio" },
] as const;

export type FilterId = (typeof FILTERS)[number]["id"];

export const END_LINE = "Older photos and files are not here. Look for them in WhatsApp.";

/** The last line of the tab. `filesOn` is true for an admin only, who can bring in an export. */
export function endLine(filesOn: boolean): string {
  if (!filesOn) return END_LINE;
  return "An export with media can bring in older photos and files. Choose “Bring in a newer file” in the menu of the group.";
}

/** What the parts of a message need of a file of the list. */
export function messageOf(f: ListedFile): FileOf {
  return { media_name: f.name, sender: f.sender, sent_at: f.sent_at ?? "" };
}

export interface FileDay {
  key: string;
  label: string;
  photos: ListedFile[];
  rows: ListedFile[];
}

/** The files by day, in the order of the list. A photo that can show stands in the grid. */
export function fileDays(files: readonly ListedFile[], now: Date = new Date()): FileDay[] {
  const days = new Map<string, FileDay>();
  for (const f of files) {
    const known = f.sent_at !== null && !Number.isNaN(new Date(f.sent_at).getTime());
    const key = known ? dayKey(f.sent_at!) : "";
    const day = days.get(key) ?? {
      key, label: known ? dayLine(f.sent_at!, now) : "Date not known", photos: [], rows: [],
    };
    days.set(key, day);
    (fileView(messageOf(f), f).how === "picture" ? day.photos : day.rows).push(f);
  }
  return [...days.values()];
}

/** The next page under the files on the screen. */
export function addPage(now: FilePage, page: FilePage): FilePage {
  const here = new Set(now.files.map((f) => f.id));
  return { files: [...now.files, ...page.files.filter((f) => !here.has(f.id))], more: page.more };
}

/**
 * The first page, read again. It takes the place of the same part of the list,
 * so a new file shows and a deleted one goes. The pages under it stay.
 */
export function freshPage(now: FilePage | null, page: FilePage): FilePage {
  const last = page.files.at(-1);
  const at = now && last ? now.files.findIndex((f) => f.id === last.id) : -1;
  if (!now || at < 0 || !page.more) return page;
  return addPage(page, { files: now.files.slice(at + 1), more: at + 1 < now.files.length ? now.more : page.more });
}

// ── The words of a refusal ──────────────────────────────────────────────────

const FILE_WORDS: Readonly<Record<string, string>> = {
  busy: "Many files open right now. Try again in a moment.",
  no_file: "This file is not here any more.",
  no_bytes: "This file is not kept here. Open it in WhatsApp.",
  store_failed: "This file did not open. Try again in a minute.",
  offline: "This file did not arrive. Check your connection, and try again.",
};

/** Our words for a code. The words of the page (`words.ts`) are about other things. */
export function fileWords(code: string): string {
  return Object.hasOwn(FILE_WORDS, code) ? FILE_WORDS[code] : FILE_WORDS.store_failed;
}

/** A file that will not come with another try. */
const FINAL = new Set(["no_file", "no_bytes"]);

// ── The loader ──────────────────────────────────────────────────────────────

/** A picture over this size waits for "Show". The gateway sends the original. */
export const AUTO_BYTES = 4 * 1024 * 1024;
/** The requests at one time: the gateway gives a member two places. */
export const PLACES = 2;
/** The pictures that the page holds. */
export const HELD = 40;
/** The wait before the one more try of a `busy` answer. */
export const BUSY_WAIT_MS = 5_000;

export type PictureState =
  | { is: "waiting" }
  | { is: "loading" }
  | { is: "shown"; url: string }
  /** The person must press "Show". `words` is the refusal, if one came. */
  | { is: "ask"; words: string | null }
  | { is: "gone"; words: string };

const WAITING: PictureState = { is: "waiting" };
const LOADING: PictureState = { is: "loading" };

interface Job {
  id: string;
  tapped: boolean;
  ctl: AbortController;
  done: Promise<Blob>;
  resolve: (blob: Blob) => void;
  reject: (err: unknown) => void;
}

/** What the loader needs of the world, so a test can give its own. */
export interface World {
  read: (chatId: string, fileId: string, signal: AbortSignal) => Promise<Blob>;
  makeUrl: (blob: Blob) => string;
  dropUrl: (url: string) => void;
}

const BROWSER: World = {
  read: readFileBytes,
  makeUrl: (blob) => URL.createObjectURL(blob),
  dropUrl: (url) => URL.revokeObjectURL(url),
};

function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const stop = () => {
      clearTimeout(timer);
      reject(new DOMException("stopped", "AbortError"));
    };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", stop);
      resolve();
    }, ms);
    if (signal.aborted) stop();
    else signal.addEventListener("abort", stop, { once: true });
  });
}

/**
 * The bytes of the files of one group. It sends one request by itself at a
 * time, and {@link PLACES} with a tap. A tap goes first.
 */
export class FileLoader {
  private readonly states = new Map<string, PictureState>();
  private readonly held = new Map<string, { blob: Blob; url: string }>();
  private readonly near = new Set<string>();
  private readonly listeners = new Map<string, Set<() => void>>();
  private waiting: Job[] = [];
  private readonly running = new Set<Job>();

  private onGone: () => void = () => undefined;

  constructor(
    private readonly chatId: string,
    private readonly world: World = BROWSER,
  ) {}

  /** What to do when the person may not read this group any more. */
  whenGone(tell: () => void): void {
    this.onGone = tell;
  }

  state = (id: string): PictureState => this.states.get(id) ?? WAITING;

  subscribe = (id: string, tell: () => void): (() => void) => {
    const all = this.listeners.get(id) ?? new Set();
    this.listeners.set(id, all.add(tell));
    return () => {
      all.delete(tell);
      if (all.size === 0) this.listeners.delete(id);
    };
  };

  /** The picture is near the screen. It loads by itself, or it asks. */
  comesNear(id: string, size: number | null): void {
    this.near.add(id);
    if (this.state(id).is !== "waiting") return;
    if (size === null || size > AUTO_BYTES) this.set(id, { is: "ask", words: null });
    else {
      this.set(id, LOADING);
      this.add(id, false).done.catch(() => undefined);
    }
  }

  /** The picture left the screen, so a load that nobody asked for stops. */
  goesAway(id: string): void {
    const held = this.held.get(id);
    if (held && this.near.has(id)) {
      // It left the screen last, so it goes last.
      this.held.delete(id);
      this.held.set(id, held);
    }
    this.near.delete(id);
    const job = this.find(id);
    if (job && !job.tapped) this.stop(job);
  }

  /** The bytes, for a tap. It joins a load that runs, and it reads no held file again. */
  async take(id: string): Promise<Blob> {
    const held = this.held.get(id);
    if (held) return held.blob;
    let job = this.find(id);
    if (job && !job.tapped) {
      job.tapped = true;
      // It may wait behind the pictures. A tap goes first.
      this.waiting.sort((a, b) => Number(b.tapped) - Number(a.tapped));
      this.next();
    } else job ??= this.add(id, true);
    return job.done;
  }

  /** "Show": the picture loads now, whatever its size. */
  show(id: string): void {
    this.set(id, LOADING);
    this.take(id).catch(() => undefined);
  }

  /** The group leaves the screen, and all of its bytes with it. */
  close(): void {
    const jobs = [...this.waiting, ...this.running];
    // First, so that no job that waits starts in the place of one that stops.
    this.waiting = [];
    for (const job of jobs) this.stop(job);
    for (const { url } of this.held.values()) this.world.dropUrl(url);
    this.held.clear();
    this.near.clear();
    this.states.clear();
  }

  private find(id: string): Job | undefined {
    return [...this.running, ...this.waiting].find((j) => j.id === id);
  }

  private set(id: string, state: PictureState): void {
    if (state.is === "waiting") this.states.delete(id);
    else this.states.set(id, state);
    for (const tell of this.listeners.get(id) ?? []) tell();
  }

  private add(id: string, tapped: boolean): Job {
    let resolve!: Job["resolve"];
    let reject!: Job["reject"];
    const done = new Promise<Blob>((yes, no) => {
      resolve = yes;
      reject = no;
    });
    const job: Job = { id, tapped, ctl: new AbortController(), done, resolve, reject };
    if (tapped) this.waiting.unshift(job);
    else this.waiting.push(job);
    this.next();
    return job;
  }

  private stop(job: Job): void {
    this.waiting = this.waiting.filter((j) => j !== job);
    this.running.delete(job);
    job.ctl.abort();
    job.reject(new DOMException("stopped", "AbortError"));
    if (this.state(job.id).is === "loading") this.set(job.id, WAITING);
    this.next();
  }

  private next(): void {
    while (this.running.size < PLACES) {
      const alone = [...this.running].some((j) => !j.tapped);
      const at = this.waiting.findIndex((j) => j.tapped || !alone);
      if (at < 0) return;
      const [job] = this.waiting.splice(at, 1);
      this.running.add(job);
      void this.run(job);
    }
  }

  private async run(job: Job): Promise<void> {
    const { signal } = job.ctl;
    const read = () => this.world.read(this.chatId, job.id, signal);
    try {
      const blob = await read().catch(async (err: unknown) => {
        if (isAbort(err) || asTeamChatError(err).code !== "busy") throw err;
        await pause(BUSY_WAIT_MS, signal);
        return read();
      });
      if (!this.running.has(job)) return;
      // Only a picture on the page is held. A download keeps nothing here.
      if (this.state(job.id).is === "loading") this.hold(job.id, blob);
      job.resolve(blob);
    } catch (err) {
      if (!this.running.has(job)) return;
      const error = asTeamChatError(err);
      if (this.state(job.id).is === "loading") {
        const words = fileWords(error.code);
        this.set(job.id, { is: FINAL.has(error.code) ? "gone" : "ask", words });
      }
      job.reject(error);
      if (closesGroup(error)) this.onGone();
    } finally {
      this.running.delete(job);
      this.next();
    }
  }

  private hold(id: string, blob: Blob): void {
    this.held.set(id, { blob, url: this.world.makeUrl(blob) });
    this.set(id, { is: "shown", url: this.held.get(id)!.url });
    // The one that left the screen the longest time ago goes first.
    for (const [old, { url }] of this.held) {
      if (this.held.size <= HELD) break;
      if (old === id || this.near.has(old)) continue;
      this.held.delete(old);
      this.world.dropUrl(url);
      this.set(old, WAITING);
    }
  }
}
