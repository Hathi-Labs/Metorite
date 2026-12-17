"use client";

/**
 * The rules of the Artifacts library (WS-60 AM-2a): the filters of the list,
 * the words on each row, the file entry that the viewer takes, and the one read
 * that tells whether the registry is on. The page is `app/artifacts/Library.tsx`, and the fence is
 * `artifactLibrary.test.ts`.
 *
 * The list is `GET /api/artifacts`. The gateway answers 404 while
 * `ARTIFACT_REGISTRY_ENABLED` is off, and then the page shows as it did before.
 */
import { useEffect, useLayoutEffect, useState } from "react";

import type { FileEntry } from "@/components/ArtifactSidebar";

/** One row of the registry, as the gateway sends it. Only the fields that the page reads. */
export interface LibraryRow {
  id: string;
  path: string;
  title: string;
  kind: string;
  mime_type: string;
  size: number;
  made_by: string;
  via: string;
  session_id: string | null;
  source_title: string | null;
  source_deleted: boolean;
  last_activity_at: string;
  stays?: boolean;
}

export type WhoMade = "all" | "agent" | "member";

export interface LibraryFilters {
  q: string;
  kind: string;
  who: WhoMade;
  /** The chat whose files show, from `?session=`. Empty for every chat. */
  session: string;
}

export const EMPTY_FILTERS: LibraryFilters = { q: "", kind: "", who: "all", session: "" };

/** The kinds that the registry sorts a file into, with the words a member reads. */
export const KIND_CHOICES: ReadonlyArray<readonly [string, string]> = [
  ["", "Any kind"],
  ["document", "Documents"],
  ["data", "Data"],
  ["html", "Web pages"],
  ["react", "Apps"],
  ["image", "Pictures"],
  ["pdf", "PDF files"],
  ["code", "Code"],
  ["archive", "Archives"],
  ["other", "Other"],
];

export const WHO_CHOICES: ReadonlyArray<readonly [WhoMade, string]> = [
  ["all", "Everyone"],
  ["agent", "Made by Mira"],
  ["member", "Uploaded by me"],
];

/** The page size of one read. The page asks for one more row than it shows. */
export const PAGE = 30;

/** The query string of one read. An empty filter adds nothing. */
export function listQuery(f: LibraryFilters, offset = 0, limit = PAGE): string {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q.trim());
  if (f.kind) p.set("kind", f.kind);
  if (f.who !== "all") p.set("by", f.who);
  if (f.session) p.set("session_id", f.session);
  p.set("limit", String(limit));
  if (offset > 0) p.set("offset", String(offset));
  return p.toString();
}

/** The filters that a link asks for: `?q=`, `?kind=`, `?by=` and `?session=`. */
export function filtersFromParams(get: (name: string) => string | null): LibraryFilters {
  const by = get("by");
  const kind = get("kind") ?? "";
  return {
    q: get("q") ?? "",
    kind: KIND_CHOICES.some(([k]) => k === kind) ? kind : "",
    who: by === "agent" || by === "member" ? by : "all",
    session: get("session") ?? "",
  };
}

/** Who made the file, in the words of the screen. */
export function madeByLabel(row: Pick<LibraryRow, "made_by" | "via">): string {
  if (row.made_by !== "member") return "Made by Mira";
  return row.via === "upload" ? "Uploaded by me" : "Saved by me";
}

/** "From chat: <title>", or a note that the chat is gone. Null for a file with no chat. */
export function fromChatLabel(row: Pick<LibraryRow, "session_id" | "source_title" | "source_deleted">): string | null {
  if (!row.session_id) return null;
  const title = (row.source_title ?? "").trim();
  if (row.source_deleted) return title ? `From chat: ${title} (deleted)` : "From a deleted chat";
  return title ? `From chat: ${title}` : "From a chat";
}

/** The address of one file. */
export function artifactHref(id: string): string {
  return `/artifacts/${encodeURIComponent(id)}`;
}

/** The content route that the viewer reads. */
export function contentUrl(id: string): string {
  return `/api/artifacts/${encodeURIComponent(id)}/content`;
}

/** The entry that `ArtifactViewerModal` takes for a row. */
export function viewerEntry(row: Pick<LibraryRow, "path" | "title" | "size" | "mime_type" | "last_activity_at">): FileEntry {
  const name = row.path.split("/").pop() || row.title;
  return { path: row.path, name, size: row.size, modified_at: row.last_activity_at, mime_type: row.mime_type };
}

/** True when the answer of the first read says the registry is on. */
export function registryIsOn(status: number): boolean {
  return status >= 200 && status < 300;
}

/** A size in bytes, in the words of the screen. */
export function sizeLabel(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** How long ago, as the other lists of the app write it. */
export function agoLabel(iso: string, now: number = Date.now()): string {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const mins = Math.floor((now - t) / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** The icon of a kind. */
export function kindIcon(kind: string): string {
  switch (kind) {
    case "image": return "FileImage";
    case "code": case "react": case "html": return "FileCode";
    case "data": return "FileSpreadsheet";
    case "archive": return "Archive";
    case "document": case "pdf": return "FileText";
    default: return "File";
  }
}

// ─── Is the registry on? ─────────────────────────────────────────────────────

let answer: boolean | null = null;
let pending: Promise<boolean> | null = null;

/** The key of a positive answer, one for each member and organization. */
export function probeKey(scope: string | null): string {
  return `cc-artifact-library:${scope ?? ""}`;
}

function scopeNow(): string | null {
  try {
    return window.localStorage.getItem("cc-appearance-scope");
  } catch {
    return null;
  }
}

function remember(on: boolean): void {
  try {
    const key = probeKey(scopeNow());
    if (on) window.sessionStorage.setItem(key, "1");
    else window.sessionStorage.removeItem(key);
  } catch {
    /* A private window keeps no answer, and the next visit asks again. */
  }
}

function remembered(): boolean {
  try {
    return window.sessionStorage.getItem(probeKey(scopeNow())) === "1";
  } catch {
    return false;
  }
}

function probe(): Promise<boolean> {
  pending ??= fetch("/api/artifacts?limit=1", { cache: "no-store" })
    .then((res) => registryIsOn(res.status))
    .catch(() => false)
    .then((on) => {
      answer = on;
      remember(on);
      return on;
    });
  return pending;
}

/** Test seam: forget the answer. */
export function resetLibraryProbe(): void {
  answer = null;
  pending = null;
}

/**
 * Whether the registry is on. `null` until the probe answers, and a caller draws
 * the page of today for `null`, so a box with the flag off shows no change. A
 * positive answer of this session is kept, so the next visit starts with the
 * Library at once. The first visit with the flag on may swap once.
 */
export function useLibraryOn(): boolean | null {
  const [on, setOn] = useState<boolean | null>(answer);
  useLayoutEffect(() => {
    if (answer === null && remembered()) setOn(true);
  }, []);
  useEffect(() => {
    let live = true;
    void probe().then((v) => {
      if (live) setOn(v);
    });
    return () => {
      live = false;
    };
  }, []);
  return on;
}
