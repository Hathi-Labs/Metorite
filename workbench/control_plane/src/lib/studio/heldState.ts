/**
 * SHARE-2c-2. The part of the page state that never goes into the page address. Pure: no React, no I/O.
 *
 * An address goes to the browser history, to a shared link and to a log. A filter on a sensitive field holds a
 * value of that field. So `usePageState` keeps such a value in the state of the page only. A reload loses it.
 *
 * `secretsOf` reads the objects of the app. It is the union over all of them, so a key that is sensitive on one
 * object stays out of the address on each page. An app with no level gets null, and nothing changes there.
 *
 * Fence: `heldState.test.ts`.
 */
import { type BarField, searchKeyOf } from "./filterBarModel";
import { isSensitive } from "./fieldLevel";
import type { PageState } from "./pageState";

/** Which parts of the state stay out of the address. */
export interface Secrets {
  /** The keys of the sensitive fields. */
  filters: ReadonlySet<string>;
  /** The search box of some list filters a sensitive field. */
  q: boolean;
}

/** The parts that the page holds, and the page and the tab that they belong to. */
export interface Held {
  at: string;
  filters: Record<string, string>;
  q?: string;
  bucket?: string;
}

type LeveledField = BarField & { sensitivity?: string | null };

export function secretsOf(objects: readonly { fields?: readonly unknown[] | null }[]): Secrets | null {
  const filters = new Set<string>();
  let q = false;
  for (const o of objects) {
    const fields = (o.fields ?? []) as readonly LeveledField[];
    const mine = new Set(fields.filter((f) => isSensitive({ sensitivity: f.sensitivity ?? undefined })).map((f) => f.key));
    mine.forEach((k) => filters.add(k));
    q ||= mine.has(searchKeyOf(fields) ?? "");
  }
  return filters.size > 0 ? { filters, q } : null;
}

/** The page and the tab of a state. A held value of one list means nothing on another one. */
export const placeOf = (s: PageState): string => `${s.page ?? ""}|${s.tab ?? ""}`;

/** Split a state in the part for the address and the part that the page holds. */
export function splitHeld(s: PageState, secrets: Secrets | null): { address: PageState; held: Held | null } {
  if (!secrets) return { address: s, held: null };
  const address: PageState = { ...s, filters: {} };
  const held: Held = { at: placeOf(s), filters: {} };
  for (const [k, v] of Object.entries(s.filters)) (secrets.filters.has(k) ? held : address).filters[k] = v;
  if (secrets.q && s.q) { held.q = s.q; delete address.q; }
  // The bucket of a chart is a group value. Its field is not in the state, so each bucket of such an app stays here.
  if (s.bucket) { held.bucket = s.bucket; delete address.bucket; }
  return { address, held: Object.keys(held.filters).length > 0 || held.q || held.bucket ? held : null };
}

/** The state of the page: the address, and the held part when it belongs to the same page and tab. */
export function joinHeld(address: PageState, held: Held | null): PageState {
  if (!held || held.at !== placeOf(address)) return address;
  return {
    ...address, filters: { ...address.filters, ...held.filters },
    ...(held.q ? { q: held.q } : {}), ...(held.bucket ? { bucket: held.bucket } : {}),
  };
}
