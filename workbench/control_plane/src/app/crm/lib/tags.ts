/**
 * The tags of the records (CRX 6e, task 6132, crm_complete.md §12): the calls, the
 * filter of a list, and the words. The server owns the rules and the limits.
 *
 * A tag filter travels in the place of a custom field with the key `~tag`
 * (`routes/crm/tags.py`). So the list, the board, the export, a saved view and the
 * bulk edit carry it with no code of their own. It holds ids, so a rename changes
 * no link and no saved view.
 */

import { invalidate } from "@/lib/dataCache";
import type { SearchHit } from "@/components/ui/SearchPicker";
import { statusAccent } from "@/lib/statusAccent";

import { call } from "./api";
import type { FieldDef } from "./fields";
import type { CustomFilter } from "./filterBar";
import type { EntitySlug } from "./types";
import type { CrmView } from "./urlState";

export type Tag = { id: string; name: string; color: string; records?: number };
export type TagList = { tags: Tag[]; can_edit: boolean };

/** The key of the filter, as the gateway reads it. */
export const TAG = "~tag";
/** The limits of the server, for the words and the box. */
export const TAG_NAME_MAX = 40;
export const TAGS_KEY = "crm:tags";

// ── The calls ──────────────────────────────────────────────────────────────

export function listTags(): Promise<TagList> {
  return call<TagList>("/tags");
}

/** With the records of each tag, for Settings. */
export function countTags(): Promise<TagList> {
  return call<TagList>("/tags?counts=true");
}

export function makeTag(name: string): Promise<Tag> {
  return call<Tag>("/tags", { method: "POST", body: JSON.stringify({ name }) });
}

export function changeTag(id: string, body: { name?: string; color?: string }): Promise<Tag> {
  return call<Tag>(`/tags/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) });
}

export function deleteTag(id: string): Promise<void> {
  return call<void>(`/tags/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function recordTags(entity: EntitySlug, id: string): Promise<Tag[]> {
  return (await call<{ tags: Tag[] }>(`/tags/on/${entity}/${encodeURIComponent(id)}`)).tags;
}

export async function putTag(entity: EntitySlug, id: string, tag: { tag_id: string } | { name: string }): Promise<Tag[]> {
  const found = await call<{ tags: Tag[] }>(`/tags/on/${entity}/${encodeURIComponent(id)}`, {
    method: "POST",
    body: JSON.stringify(tag),
  });
  return found.tags;
}

export async function takeTag(entity: EntitySlug, id: string, tagId: string): Promise<Tag[]> {
  const found = await call<{ tags: Tag[] }>(
    `/tags/on/${entity}/${encodeURIComponent(id)}/${encodeURIComponent(tagId)}`,
    { method: "DELETE" },
  );
  return found.tags;
}

/** Each read of a tag reads again. */
export function tagsChanged(): void {
  invalidate(TAGS_KEY);
}

// ── The box that picks or makes one ────────────────────────────────────────

const NEW = "new:";

/** A name as one tag: the fold of the server. */
export function foldTag(name: string): string {
  return name.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
}

/** The tags that match the words, then "New tag" when no tag has that name. */
export function tagHits(tags: readonly Tag[], words: string, skip: readonly Tag[] = []): SearchHit[] {
  const wanted = foldTag(words);
  const hits = tags
    .filter((t) => !skip.some((s) => s.id === t.id) && foldTag(t.name).includes(wanted))
    .map((t) => ({ id: t.id, name: t.name }));
  const known = tags.some((t) => foldTag(t.name) === wanted);
  if (wanted && !known && !words.includes(",")) {
    const name = words.split(/\s+/).filter(Boolean).join(" ").slice(0, TAG_NAME_MAX);
    hits.push({ id: `${NEW}${name}`, name: `New tag: ${name}` });
  }
  return hits;
}

/** The name of a new tag that a hit asks for, or null for a tag that is there. */
export function newName(hitId: string): string | null {
  return hitId.startsWith(NEW) ? hitId.slice(NEW.length) : null;
}

// ── The filter of a list ───────────────────────────────────────────────────

const GONE = "A deleted tag";

function tagDef(tags: readonly Tag[] | null, asked: readonly string[] = []): FieldDef {
  const options = (tags ?? []).map((t) => ({ value: t.id, label: t.name }));
  for (const id of asked) {
    // A filter never goes silent: the chip names a tag that is gone.
    if (!tags?.some((t) => t.id === id)) options.push({ value: id, label: tags ? GONE : "Loading…" });
  }
  return { key: TAG, api_name: TAG, label: "Tag", type: "select", options, position: 0, visible: true, source: "native" };
}

/** "Tag" in the filter bar. With no tag and no filter there is nothing to pick. */
export function tagFilters(
  on: boolean,
  tags: readonly Tag[] | null,
  view: Pick<CrmView, "custom">,
): CustomFilter[] {
  const def = tagDef(tags, view.custom[TAG]);
  return on && (def.options ?? []).length > 0 ? [{ def, kind: "options" }] : [];
}

/** The definitions that check a view, with the tag filter while tags are on. */
export function withTags(defs: FieldDef[] | null, on: boolean): FieldDef[] | null {
  return on && defs !== null ? [...defs, tagDef(null)] : defs;
}

// ── The words and the colours ──────────────────────────────────────────────

/** The classes of a tag. `statusAccent.ts` is the one vocabulary of colours. */
export function tagChip(color: string): string {
  return statusAccent({ color }).chip;
}

export function recordsText(n: number): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? "record" : "records"}`;
}

/** What a delete does, with the count that the server gave now. */
export function deleteText(tag: Tag): string {
  return `It comes off ${recordsText(tag.records ?? 0)}. No record is deleted. A saved view of this tag then shows no record. You cannot undo this.`;
}
