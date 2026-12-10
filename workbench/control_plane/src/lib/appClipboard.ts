/**
 * The app clipboard (task 5785). A browser cannot put an arbitrary file on the
 * OS clipboard, so Copy on a file chip stores ONE reference here, and a paste
 * in a mail draft attaches it. The server reads the bytes, with the access
 * check of the download of that file, so nothing is uploaded again.
 *
 * The store is localStorage, in the namespace of the member and the org
 * (`chatKey("clipboard")`), so another tab sees it, another member of the same
 * browser sees nothing, and a sign-out clears it. A reference expires after 30
 * minutes.
 */
import { chatKey } from "@/lib/sessions";

export type ClipRef =
  | { kind: "email_attachment"; id: string; name: string; size: number }
  | { kind: "workspace_file"; path: string; agent?: string; name: string; size: number };

/** A reference lives this long. */
export const CLIP_TTL_MS = 30 * 60 * 1000;
/** The window event that says the clipboard changed in THIS tab. */
export const CLIP_EVENT = "cc-app-clipboard-change";

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
type Stored = { ref: ClipRef; at: number };

function defaultStore(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function validRef(r: unknown): r is ClipRef {
  if (!r || typeof r !== "object") return false;
  const o = r as Record<string, unknown>;
  if (typeof o.name !== "string" || typeof o.size !== "number") return false;
  if (o.kind === "email_attachment") return typeof o.id === "string" && o.id.length > 0;
  if (o.kind === "workspace_file") return typeof o.path === "string" && o.path.length > 0;
  return false;
}

function announce(): void {
  try {
    if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
      window.dispatchEvent(new Event(CLIP_EVENT));
    }
  } catch {
    /* no window: nothing to tell */
  }
}

/** Store *ref*. False when no member is bound or the storage is off. */
export function copyRef(
  ref: ClipRef,
  now: number = Date.now(),
  key: string | null = chatKey("clipboard"),
  store: Store | null = defaultStore(),
): boolean {
  if (!key || !store || !validRef(ref)) return false;
  try {
    store.setItem(key, JSON.stringify({ ref, at: now } satisfies Stored));
  } catch {
    return false;
  }
  announce();
  return true;
}

/** The reference of this member, or null when none is held or it expired. */
export function readRef(
  now: number = Date.now(),
  key: string | null = chatKey("clipboard"),
  store: Store | null = defaultStore(),
): ClipRef | null {
  if (!key || !store) return null;
  try {
    const raw = store.getItem(key);
    if (!raw) return null;
    const got = JSON.parse(raw) as Partial<Stored>;
    if (!got || typeof got.at !== "number" || !validRef(got.ref)) {
      store.removeItem(key);
      return null;
    }
    if (now - got.at >= CLIP_TTL_MS || now < got.at - 60_000) {
      store.removeItem(key);
      return null;
    }
    return got.ref;
  } catch {
    return null;
  }
}

/** Empty the clipboard of this member. */
export function clearRef(
  key: string | null = chatKey("clipboard"),
  store: Store | null = defaultStore(),
): void {
  if (!key || !store) return;
  try {
    store.removeItem(key);
  } catch {
    /* storage off */
  }
  announce();
}

/**
 * Copy also writes the file's name as text to the OS clipboard, so a paste into
 * another app shows something. A paste of exactly that name, while the
 * reference is held, is the paste of the reference. Any other text stays text.
 */
export function pasteIsTheRef(text: string, ref: ClipRef | null): boolean {
  return !!ref && text.trim() !== "" && text.trim() === ref.name.trim();
}

/** The reference as the toast and the chip name it. */
export function refLabel(ref: ClipRef): string {
  return ref.name || (ref.kind === "workspace_file" ? ref.path.split("/").pop() ?? "file" : "file");
}

/** The path prefix that the gateway reads as a mail attachment (`email-attachment:<id>`). */
export const EMAIL_ATTACHMENT_PREFIX = "email-attachment:";

/**
 * The entry of a draft's `artifacts` list for a pasted reference. A mail
 * attachment rides under the prefix, and the gateway reads it with the access
 * check of the download. A workspace file is the ref that the picker makes.
 */
export function refToArtifact(ref: ClipRef): { path: string; name: string; agent?: string } {
  return ref.kind === "email_attachment"
    ? { path: `${EMAIL_ATTACHMENT_PREFIX}${ref.id}`, name: ref.name }
    : { path: ref.path, name: ref.name, ...(ref.agent ? { agent: ref.agent } : {}) };
}
