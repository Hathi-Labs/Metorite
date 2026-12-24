/**
 * The signed-in member, as a custom screen reads it (STU-CF-R4, task 5554).
 *
 * `cc.me` of the screen SDK holds `{ email, name }` of the VIEWER, and nothing else about them. The
 * parent fills it from the session it already has (`useAccess`), and `buildScreenSdk` puts it in the
 * frame as a frozen value. The frame never asks for it, so it needs no bridge call and holds no other
 * identity data (no id, no role, no organization). A screen reads it with `useMe()` of the kit.
 *
 * The preview doors (`sampleRows.ts`, `sampleDoor.ts`) carry `SAMPLE_ME` in `door.me`, so a draft
 * shows a sample member and never the real one. Pure: no React import, so a frame and a test both use it.
 */
import { personDisplayName } from "@/lib/personName";

/** The member who views the screen. Never an id, a role or a credential. */
export interface ScreenMe {
  /** The lower-case email address of the member. Empty when no session is known. */
  email: string;
  /** How the member reads: a name with capitals, or the left half of the address. */
  name: string;
}

/** The sample member of a preview door. The same person as the sample lists (`sampleRows.ts`). */
export const SAMPLE_ME: ScreenMe = Object.freeze({ email: "meera@example.com", name: "Meera Iyer" });

/** The most characters of each value. The values go into the document of the frame. */
const MAX_ME_CHARS = 254;

const capitalise = (word: string): string => (word ? word[0].toUpperCase() + word.slice(1) : word);

/**
 * `{ email, name }` for the address of the session. The session holds no display name, so the name is the
 * left half of the address with capitals: `asha.rao@acme.in` reads `Asha Rao`.
 */
export function meOf(email: string | null | undefined): ScreenMe {
  const address = (email ?? "").trim().toLowerCase().slice(0, MAX_ME_CHARS);
  if (!address) return { email: "", name: "" };
  const left = personDisplayName(null, address);
  const name = left.split(/[._\-+\s]+/).filter(Boolean).map(capitalise).join(" ") || left;
  return { email: address, name: name.slice(0, MAX_ME_CHARS) };
}

/** A value of an unknown source as a `ScreenMe`: two strings, each cut, and nothing else. */
export function cleanMe(raw: unknown): ScreenMe {
  const o = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const text = (v: unknown): string => (typeof v === "string" ? v.slice(0, MAX_ME_CHARS) : "");
  return { email: text(o.email), name: text(o.name) };
}

/**
 * The member who views this screen: `window.cc.me` of the frame. An old page that sets none gives the sample
 * member, so a screen draws in every place. It is not a React hook of state: the value is fixed for the life
 * of the frame, so the call is safe in a render and in a handler.
 *
 *     const me = useMe();                         // { email: "asha.rao@acme.in", name: "Asha Rao" }
 *     const mine = claims.filter((c) => c.claimant === me.email);
 */
export function useMe(): ScreenMe {
  const given = typeof window === "undefined" ? undefined : (window as unknown as { cc?: { me?: unknown } }).cc?.me;
  if (!given || typeof given !== "object") return SAMPLE_ME;
  let me = CLEANED.get(given);
  if (!me) {
    me = Object.freeze(cleanMe(given));
    CLEANED.set(given, me);
  }
  return me;
}

/** One clean value for each `cc.me`, so the identity of `useMe()` is stable in a dependency list. */
const CLEANED = new WeakMap<object, ScreenMe>();
