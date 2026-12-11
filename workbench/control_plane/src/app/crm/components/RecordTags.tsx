"use client";

/**
 * The tags of one record, at the top of its page (CRX 6e, task 6132).
 *
 * Each tag is a chip with a remove button. "Add a tag" opens the one search box: it
 * finds a tag, or it offers "New tag" for a name that no tag has. The page mounts
 * it with `CRM_TAGS_ORGS` on only.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import SearchPicker from "@/components/ui/SearchPicker";
import { failureWords } from "@/lib/failureWords";
import { useCachedResource } from "@/lib/useCachedResource";

import { TRY_AGAIN } from "../lib/api";
import * as tg from "../lib/tags";
import type { Tag } from "../lib/tags";
import type { EntitySlug } from "../lib/types";

/** The box that picks a tag or makes one. The caller does the write. */
export function TagSearch({
  tags,
  skip = [],
  value = null,
  autoFocus = false,
  disabled = false,
  onPick,
}: {
  tags: readonly Tag[];
  skip?: readonly Tag[];
  value?: Tag | null;
  autoFocus?: boolean;
  disabled?: boolean;
  /** A tag, the name of a new one, or null for "Clear". */
  onPick: (pick: { tag_id: string } | { name: string } | null) => void;
}) {
  return (
    <SearchPicker
      label="Tag"
      aria-label="Find or name a tag"
      placeholder="Find or name a tag"
      search={async (words) => tg.tagHits(tags, words, skip)}
      searchKey={`${tags.map((t) => t.id + t.name).join()}|${skip.map((t) => t.id).join()}`}
      searchEmpty
      wait={0}
      value={value ? { id: value.id, name: value.name } : null}
      clearable={value !== null}
      autoFocus={autoFocus}
      disabled={disabled}
      onChange={(hit) => {
        if (hit === null) return onPick(null);
        const name = tg.newName(hit.id);
        onPick(name === null ? { tag_id: hit.id } : { name });
      }}
    />
  );
}

/** The chips, drawn from props only. */
export function TagChips({ tags, busy, onRemove }: { tags: readonly Tag[]; busy: boolean; onRemove: (tag: Tag) => void }) {
  return (
    <ul className="contents" aria-label="Tags">
      {tags.map((tag) => (
        <li
          key={tag.id}
          className={`inline-flex max-w-full items-center rounded-md py-0.5 pl-2 text-xs ${tg.tagChip(tag.color)}`}
        >
          <span className="min-w-0 truncate" title={tag.name}>
            {tag.name}
          </span>
          <Button
            variant="ghost"
            size="icon-xs"
            icon="X"
            className="text-current"
            disabled={busy}
            aria-label={`Take off the tag ${tag.name}`}
            title="Take off"
            onClick={() => onRemove(tag)}
          />
        </li>
      ))}
    </ul>
  );
}

export default function RecordTags({
  entity,
  id,
  all,
  onChanged,
}: {
  entity: EntitySlug;
  id: string;
  /** The tags of the company. */
  all: readonly Tag[];
  /** The tags of this record changed. */
  onChanged?: () => void;
}) {
  const read = useCachedResource<Tag[]>(`${tg.TAGS_KEY}:on:${entity}:${id}`, () => tg.recordTags(entity, id));
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The answer of the last write, until the next answer of the read.
  const [saved, setSaved] = useState<{ tags: Tag[]; over: Tag[] | null } | null>(null);
  const tags = saved && saved.over === (read.data ?? null) ? saved.tags : (read.data ?? null);

  const write = async (doing: () => Promise<Tag[]>) => {
    setBusy(true);
    setError(null);
    try {
      setSaved({ tags: await doing(), over: read.data ?? null });
      setAdding(false);
      tg.tagsChanged();
      onChanged?.();
    } catch (exc) {
      setError(failureWords(exc, TRY_AGAIN));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-record-tags="" className="shrink-0 border-b border-border px-4 py-2">
      <div className="flex min-h-7 flex-wrap items-center gap-1.5">
        {tags === null ? (
          <p className="text-xs text-muted-foreground" role="status">
            {read.error ? "The tags did not load." : "Loading the tags…"}
          </p>
        ) : (
          <>
            <TagChips tags={tags} busy={busy} onRemove={(tag) => void write(() => tg.takeTag(entity, id, tag.id))} />
            {adding ? (
              <div className="flex min-w-0 items-center gap-1">
                <div className="w-52 max-w-full">
                  <TagSearch
                    tags={all}
                    skip={tags}
                    autoFocus
                    disabled={busy}
                    onPick={(pick) => pick && void write(() => tg.putTag(entity, id, pick))}
                  />
                </div>
                <Button variant="ghost" size="sm" onClick={() => setAdding(false)}>
                  Cancel
                </Button>
              </div>
            ) : (
              <Button variant="ghost" size="sm" icon="Tag" disabled={busy} onClick={() => setAdding(true)}>
                Add a tag
              </Button>
            )}
          </>
        )}
      </div>
      {error && (
        <p className="mt-1 text-xs text-destructive" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
