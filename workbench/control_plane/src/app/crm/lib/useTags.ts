"use client";

// The read of the tags (CRX 6e, task 6132). `GET /crm/mode` says whether they are
// on, so an org off the flag sends no request. The rules are in `tags.ts`.

import { useCachedResource } from "@/lib/useCachedResource";

import { TAGS_KEY, countTags, listTags, type Tag, type TagList } from "./tags";
import { useModeRead } from "./useCrmMode";

export type TagsState = {
  /** True when `CRM_TAGS_ORGS` holds this Native organization. */
  on: boolean;
  /** True until the first answer of the mode read. */
  unknown: boolean;
  tags: Tag[] | null;
  error: string | null;
  refresh: () => void;
};

export function useTags(counts = false): TagsState {
  const mode = useModeRead(true);
  const on = mode.body?.tags === true;
  const res = useCachedResource<TagList>(
    on ? (counts ? `${TAGS_KEY}:counts` : TAGS_KEY) : null,
    counts ? countTags : listTags,
  );
  return { on, unknown: mode.loading, tags: on ? (res.data?.tags ?? null) : null, error: res.error, refresh: res.refresh };
}
