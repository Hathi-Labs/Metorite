/**
 * Duplicates and merge of the CRM (CRX 6b, task 6131, crm_complete.md §12).
 *
 * The words and the calls of Settings → Duplicates. The server finds the pairs,
 * and it checks who may merge. This file holds no rule of its own.
 */

import { call } from "./api";
import { shortDate } from "./format";

export type MergeEntity = "leads" | "contacts" | "organizations";

export type MergeRecord = {
  id: string;
  title: string;
  email: string | null;
  phone: string | null;
  company: string | null;
  website: string | null;
  owner_email: string | null;
  created_at: string;
  last_activity_at: string | null;
};

/** `a` is the older record. `why`: "Same email". */
export type Pair = { a: MergeRecord; b: MergeRecord; why: string };

export type PairPage = {
  total: number;
  page: number;
  page_size: number;
  /** The CRM holds more duplicates than one read compares. */
  capped: boolean;
  rows: Pair[];
};

export type MergeField = { key: string; label: string; keep: string; other: string };

export type Comparison = {
  keep: MergeRecord;
  other: MergeRecord;
  fields: MergeField[];
  /** "2 deals", "14 timeline entries". */
  moves: string[];
  notes: string[];
  refusal: string | null;
  seen: string[];
};

export type Merged = { id: string; title: string; change_id: string; moved: number };

// ── The calls ──────────────────────────────────────────────────────────────

export function listPairs(entity: MergeEntity, page = 1): Promise<PairPage> {
  return call<PairPage>(`/duplicates/${entity}?page=${page}`);
}

export function compare(entity: MergeEntity, keep: string, other: string): Promise<Comparison> {
  const query = new URLSearchParams({ keep, other });
  return call<Comparison>(`/duplicates/${entity}/compare?${query}`);
}

export function mergeTwo(
  entity: MergeEntity,
  two: Comparison,
  picks: readonly string[],
): Promise<Merged> {
  return call<Merged>(`/${entity}/${encodeURIComponent(two.keep.id)}/merge`, {
    method: "POST",
    body: JSON.stringify({ other: two.other.id, picks, seen: two.seen }),
  });
}

/** Take a merge back. It gives the sentence that says what came back and what stayed. */
export async function undoMerge(changeId: string): Promise<string> {
  const done = await call<{ change: { summary: string } }>(
    `/merges/${encodeURIComponent(changeId)}/undo`,
    { method: "POST" },
  );
  return done.change.summary;
}

// ── The words ──────────────────────────────────────────────────────────────

export const DUP_TITLE = "Duplicates";
export const DUP_NOTE =
  "Two records that look like the same one. Compare them, pick the values to keep, and merge. You can undo a merge for 30 days.";
export const DUP_CAPPED =
  "Your CRM has more duplicates than one list shows. Merge some, and the next ones come up.";
export const DUP_CAPPED_EMPTY =
  "The list read a part of your CRM and found no duplicates there. There can be more.";

export const ENTITY_CHOICES = [
  { value: "leads", label: "Leads" },
  { value: "contacts", label: "People" },
  { value: "organizations", label: "Companies" },
];
const MANY: Record<MergeEntity, string> = {
  leads: "leads",
  contacts: "people",
  organizations: "companies",
};

export function dupEmpty(entity: MergeEntity): string {
  return `No two ${MANY[entity]} look the same.`;
}

/** "Acme · asha@x.in · 98450 12345 · Added 3 Dec". */
export function recordLine(r: MergeRecord): string {
  return [r.company, r.email, r.phone, r.website, `Added ${shortDate(r.created_at)}`]
    .filter(Boolean)
    .join(" · ");
}

/** The fields that start on the other record: the kept one holds nothing there. */
export function firstPicks(fields: readonly MergeField[]): string[] {
  return fields.filter((f) => !f.keep && f.other).map((f) => f.key);
}

/** The fields where the two differ, so a person picks. */
export function differing(fields: readonly MergeField[]): MergeField[] {
  return fields.filter((f) => f.keep !== f.other);
}

export function mergeCopy(entity: MergeEntity, two: Comparison) {
  return {
    title: `Merge these two ${MANY[entity]}?`,
    subject: two.keep.title,
    body: `${two.other.title} goes to the Recycle bin, and ${two.keep.title} takes its rows and the values that you picked. You can undo it for 30 days.`,
    confirm: "Merge",
  };
}

/** "Asha Rao and A. Rao are one record now. 14 rows moved." */
export function mergedLine(done: Merged): string {
  const rows = done.moved === 1 ? "1 row" : `${done.moved} rows`;
  return done.moved === 0 ? `Merged into ${done.title}.` : `Merged into ${done.title}. ${rows} moved.`;
}
