/**
 * The Recycle bin of the CRM (CRX 6d, task 6114, crm_complete.md §12).
 *
 * The words and the calls of Settings → Recycle bin, and of the Undo of a
 * delete. The server keeps a deleted record for 30 days, and it checks who may
 * put it back. This file holds no rule of its own.
 */

import { invalidate } from "@/lib/dataCache";

import { call, CrmError } from "./api";
import { undoMerge } from "./merge";
import { dateTime, shortDate } from "./format";
import type { EntitySlug } from "./types";
import { ENTITY_NOUN } from "./views";

export type BinRow = {
  id: string;
  entity: EntitySlug;
  record_id: string;
  title: string;
  deleted_by: string;
  deleted_at: string;
  /** When it goes for good. */
  goes_at: string;
  timeline_count: number;
  left_out: number;
  links_left_out: number;
  /** The change that merged it into another record (6b). Its Undo brings it back. */
  merge_id?: string | null;
};

export type BinPage = {
  total: number;
  /** False while the bin is off: a record can still be deleted for good. */
  can_restore: boolean;
  page: number;
  page_size: number;
  rows: BinRow[];
};

/** `said`: what is not as it was, one sentence each. Empty: all of it is back. */
export type Restored = { entity: EntitySlug; record_id: string; title: string; said: string[] };

// ── The calls ──────────────────────────────────────────────────────────────

/**
 * With the bin off, the server lists what it still holds, and it answers 404 (a Mirror
 * CRM: 409) when nothing is left. Both are an empty bin. As an error they would keep the
 * old rows on the screen, so a person that an admin just erased would stay there.
 */
export async function listBin(q: string, page = 1): Promise<BinPage> {
  const query = new URLSearchParams({ page: String(page) });
  if (q) query.set("q", q);
  try {
    return await call<BinPage>(`/recycle?${query}`);
  } catch (err) {
    const gone = err instanceof CrmError
      && (err.status === 404 || err.code === "mirror_mode_recycle");
    if (!gone) throw err;
    return { total: 0, can_restore: false, page: 1, page_size: 50, rows: [] };
  }
}

export function putBack(id: string): Promise<Restored> {
  return call<Restored>(`/recycle/${encodeURIComponent(id)}/restore`, { method: "POST" });
}

/** The Undo of the merge that took *row* away (6b). */
export async function unmerge(row: BinRow): Promise<Restored> {
  const done = await undoMerge(row.merge_id ?? "");
  return { entity: row.entity, record_id: row.record_id, title: row.title, said: [done] };
}

export function removeForGood(id: string): Promise<void> {
  return call<void>(`/recycle/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/** A record that went or came back changed the lists, the board and the counts. */
export function wakeCrm(): void {
  invalidate("crm:");
}

// ── The words ──────────────────────────────────────────────────────────────

export const BIN_TITLE = "Recycle bin";
export const BIN_NOTE =
  "A deleted record stays here for 30 days, with its timeline. Then it goes for good.";
export const BIN_OFF_NOTE =
  "The Recycle bin is off, so nothing can be put back. You can delete each record here for good.";
export const BIN_EMPTY = "The Recycle bin is empty.";

/** "Lead · Deleted by asha@x.in on 3 Dec, 2:10 pm · Goes for good on 2 Jan". */
export function binLine(row: BinRow): string {
  const who = row.deleted_by === "zoho" ? "Zoho" : row.deleted_by;
  if (row.merge_id)
    return `${ENTITY_NOUN[row.entity]} · Merged by ${who} on ${dateTime(row.deleted_at)} · Goes for good on ${shortDate(row.goes_at)}`;
  return `${ENTITY_NOUN[row.entity]} · Deleted by ${who} on ${dateTime(row.deleted_at)} · Goes for good on ${shortDate(row.goes_at)}`;
}

/** "3 timeline entries", or null for none. */
export function binTimeline(row: BinRow): string | null {
  const n = row.timeline_count;
  const left = row.left_out > 0 ? `, and the ${row.left_out} oldest were not kept` : "";
  const parts = n === 0 ? [] : [`${n} timeline ${n === 1 ? "entry" : "entries"}${left}`];
  if (row.links_left_out > 0) parts.push(`${row.links_left_out} links were not kept`);
  return parts.length > 0 ? parts.join(" · ") : null;
}

/** The question before a delete. `title` goes in its own line of the dialog. */
export function deleteCopy(entity: EntitySlug): { title: string; body: string; confirm: string } {
  const noun = ENTITY_NOUN[entity].toLowerCase();
  return {
    title: `Delete this ${noun}?`,
    body: "It goes to the Recycle bin with its timeline. A CRM admin can put it back for 30 days.",
    confirm: "Delete",
  };
}

export const FOR_GOOD = {
  title: "Delete this record for good?",
  body: "It goes now, with its timeline. Nobody can put it back.",
  confirm: "Delete for good",
};
