/**
 * The bulk edit: one change of many records (CRX 6c, task 6130, crm_complete.md
 * §12). The ticks of a list, the calls and the words. The server owns the count,
 * the rules and the Undo, so this file draws no rule of its own.
 */

import { call } from "./api";
import type { FieldDef } from "./fields";
import { ME, type CrmOwner } from "./filterBar";
import { activeFilterChips, type FilterField } from "./filterFields";
import type { EntitySlug } from "./types";
import type { CrmView } from "./urlState";

// ── The ticks ──────────────────────────────────────────────────────────────

/** The records that are ticked: some by id, or each one of the list query. */
export type Picked = { all: boolean; ids: readonly string[] };

export const NO_PICK: Picked = { all: false, ids: [] };

/** The most records that a person ticks one at a time. The server has the same. */
export const MAX_TICKED = 1000;

export function isPicked(picked: Picked, id: string): boolean {
  return picked.all || picked.ids.includes(id);
}

/** How many records the edit takes. */
export function pickedCount(picked: Picked, total: number): number {
  return picked.all ? total : picked.ids.length;
}

/** No more ticks fit. The bar then says "Use Select all". */
export function atCap(picked: Picked): boolean {
  return !picked.all && picked.ids.length >= MAX_TICKED;
}

export const CAP_TEXT = `You can tick ${MAX_TICKED.toLocaleString("en-US")} at most. Use Select all.`;

/** One tick. To untick a row of "all" keeps the rows on screen, without that one. */
export function togglePick(picked: Picked, id: string, onScreen: readonly string[]): Picked {
  if (picked.all) return { all: false, ids: onScreen.filter((x) => x !== id).slice(0, MAX_TICKED) };
  if (atCap(picked) && !picked.ids.includes(id)) return picked;
  return {
    all: false,
    ids: picked.ids.includes(id) ? picked.ids.filter((x) => x !== id) : [...picked.ids, id],
  };
}

/** The box of the heading: each row on screen, or none. */
export function pickScreen(on: boolean, onScreen: readonly string[]): Picked {
  return on ? { all: false, ids: onScreen.slice(0, MAX_TICKED) } : NO_PICK;
}

// ── The calls ──────────────────────────────────────────────────────────────

export type BulkRun = {
  id: string;
  entity: EntitySlug;
  title: string;
  state: "draft" | "running" | "done" | "undone";
  paused: boolean;
  total: number;
  done: number;
  counts: Record<string, number>;
  change_id?: string | null;
  can_undo: boolean;
  left_out: { name: string; why: string }[];
};

const one = (id: string) => `/bulk/${encodeURIComponent(id)}`;

export async function bulkFields(entity: EntitySlug): Promise<FieldDef[]> {
  return (await call<{ fields: FieldDef[] }>(`/bulk/fields/${entity}`)).fields;
}

/**
 * The query of the count. `query` is the query string of the list on screen, so
 * the server reads the same records as the list. Ticked ids need no query.
 */
export function bulkQuery(entity: EntitySlug, picked: Picked, query: string): string {
  const params = new URLSearchParams(picked.all ? query : "");
  params.set("entity", entity);
  return params.toString();
}

/** Freeze the records and count what would change. It changes nothing. */
export function makeBulk(
  entity: EntitySlug,
  picked: Picked,
  query: string,
  field: string,
  value: unknown,
): Promise<BulkRun> {
  return call<BulkRun>(`/bulk?${bulkQuery(entity, picked, query)}`, {
    method: "POST",
    body: JSON.stringify({ field, value, ...(picked.all ? {} : { ids: picked.ids }) }),
  });
}

export function getBulk(id: string): Promise<BulkRun> {
  return call<BulkRun>(one(id));
}

export function removeBulk(id: string): Promise<void> {
  return call<void>(one(id), { method: "DELETE" });
}

export function startBulk(id: string): Promise<BulkRun> {
  return call<BulkRun>(`${one(id)}/start`, { method: "POST" });
}

export function stopBulk(id: string): Promise<BulkRun> {
  return call<BulkRun>(`${one(id)}/stop`, { method: "POST" });
}

/** Put the old values back, with the one Undo of the Change history. */
export function undoBulk(id: string): Promise<BulkRun> {
  return call<BulkRun>(`${one(id)}/undo`, { method: "POST" });
}

export const bulkAct = { start: startBulk, stop: stopBulk, undo: undoBulk };

// ── The words ──────────────────────────────────────────────────────────────

const NOUNS: Record<EntitySlug, [string, string]> = {
  leads: ["lead", "leads"],
  deals: ["deal", "deals"],
  contacts: ["person", "people"],
  organizations: ["company", "companies"],
};

/** What the check says before a start. Only a new owner is told of the records. */
export function quietText(owner: boolean): string {
  return `Nobody gets a message.${owner ? " A new owner sees the records in the list." : ""}`;
}

/** The filters in force, in words, so "All 30 leads" says which 30. */
export function filterWords(
  view: CrmView,
  fields: readonly FilterField[],
  names: { statuses: readonly { id: string; name: string }[]; owners: readonly CrmOwner[] | null },
): string[] {
  const out: string[] = [];
  if (view.q.trim()) out.push(`Search: ${view.q.trim()}`);
  const stage = names.statuses.find((s) => s.id === view.statusId);
  if (stage) out.push(stage.name);
  if (view.owner) {
    const who = view.owner.toLowerCase();
    out.push(`Owner: ${who === ME ? "me" : (names.owners?.find((o) => o.email.toLowerCase() === who)?.name ?? view.owner)}`);
  }
  return [...out, ...activeFilterChips(view, fields).map((chip) => chip.label)];
}

export function countText(n: number, entity: EntitySlug): string {
  return `${n.toLocaleString("en-US")} ${NOUNS[entity][n === 1 ? 0 : 1]}`;
}

export function selectedText(picked: Picked, total: number, entity: EntitySlug, filters: readonly string[] = []): string {
  if (picked.all) return `All ${countText(total, entity)} selected${filters.length > 0 ? `. Filter: ${filters.join(", ")}` : ""}`;
  return `${countText(picked.ids.length, entity)} selected`;
}

/** "Select all 214 leads", and what "all" means when a filter is on. */
export function selectAllText(total: number, entity: EntitySlug, filtered: boolean): string {
  return `Select all ${countText(total, entity)}${filtered ? " of this filter" : ""}`;
}

/** The lines of the check, before anything changes. */
export function planLines(run: BulkRun): string[] {
  const { change = 0, same = 0, gone = 0 } = run.counts;
  const lines = [`${countText(change, run.entity)} will change.`];
  if (same) lines.push(`${countText(same, run.entity)} already ${same === 1 ? "has" : "have"} this value.`);
  if (gone) lines.push(`${countText(gone, run.entity)} cannot change: deleted since you selected.`);
  return lines;
}

export function startText(run: BulkRun): string {
  return `Change ${countText(run.counts.change ?? 0, run.entity)}`;
}

/** What it did, in one line. */
export function resultText(run: BulkRun): string {
  const c = run.counts;
  if (run.state === "undone") {
    const parts = [`${countText(c.back ?? 0, run.entity)} put back`];
    if (c.kept) parts.push(`${c.kept.toLocaleString("en-US")} kept, because somebody changed the value since`);
    if (c.gone) parts.push(`${c.gone.toLocaleString("en-US")} deleted since`);
    return `${parts.join(", ")}.`;
  }
  const parts = [`${countText(c.changed ?? 0, run.entity)} changed`];
  if (c.skipped) parts.push(`${c.skipped.toLocaleString("en-US")} had the value already`);
  if (c.bad) parts.push(`${c.bad.toLocaleString("en-US")} did not change`);
  // A run that somebody stopped, or that stood still for a day.
  const left = run.total - (c.changed ?? 0) - (c.skipped ?? 0) - (c.bad ?? 0);
  if (left > 0) parts.push(`${left.toLocaleString("en-US")} not reached`);
  return `${parts.join(", ")}.`;
}

export function progressText(run: BulkRun): string {
  return `${run.done.toLocaleString("en-US")} of ${countText(run.total, run.entity)}`;
}
