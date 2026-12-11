// ── The value groups of the lead source (CRX rung 2b, task 6056) ───────────
//
// Spec: crm_complete.md §5 2b. A lead source is free text, so one source has
// many names. A CRM admin puts the names that mean the same into one group,
// in CRM settings → Group values (`components/ValueGroupsCard.tsx`). The
// filter bar of the leads then offers the groups. The server counts them.
//
// This file holds the calls, the words, the Undo of each write and the filter
// of the bar. Each rule is pure, so a test drives it with no browser.
//
// ⚠️ A value is text that a stranger can type on a web form. It is drawn as
// text, and never as markup.
//
// Fence: `components/crmValueGroups.test.ts`.

import { invalidate } from "@/lib/dataCache";
import type { ActionSpec } from "@/lib/useAction";

import { call } from "./api";
import type { FieldDef } from "./fields";
import type { CustomFilter } from "./filterBar";
import type { EntitySlug } from "./types";
import { keepInScope } from "./undoScope";
import type { CrmView } from "./urlState";

export type ValueCount = { value: string; records: number };

export type GroupState = "proposed" | "approved";

export type ValueGroup = {
  id: string;
  label: string;
  state: GroupState;
  records: number;
  values: ValueCount[];
};

/** The body of `GET /crm/value-groups`, and of each write. */
export type ValueGroupsBody = {
  entity: string;
  field: string;
  /** The name of the field: "Lead source". */
  label: string;
  groups: ValueGroup[];
  /** The values outside each group, the most leads first. */
  values: ValueCount[];
  /** The count of values that the answer left out. */
  more: number;
  can_edit: boolean;
  can_suggest: boolean;
};

export type GroupPatch = {
  label?: string;
  add?: string[];
  remove?: string[];
  state?: GroupState;
};

// ── The calls ──────────────────────────────────────────────────────────────

const FIELD = { entity: "leads", field: "lead_source" } as const;

/** The cache key of the one read. */
export const VALUE_GROUPS_KEY = "crm:value-groups:leads:lead_source";

export function readValueGroups(): Promise<ValueGroupsBody> {
  return call<ValueGroupsBody>("/value-groups?entity=leads&field=lead_source");
}

/** Each write wakes every CRM read, whatever the answer was. */
async function wake<T>(run: () => Promise<T>): Promise<T> {
  try {
    return await run();
  } finally {
    invalidate("crm:");
  }
}

export function createGroup(
  label: string,
  values: string[],
  state: GroupState = "approved",
): Promise<ValueGroupsBody> {
  return wake(() =>
    call<ValueGroupsBody>("/value-groups", {
      method: "POST",
      body: JSON.stringify({ ...FIELD, label, values, state }),
    }),
  );
}

export function patchGroup(id: string, body: GroupPatch): Promise<ValueGroupsBody> {
  return wake(() =>
    call<ValueGroupsBody>(`/value-groups/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  );
}

export function deleteGroup(id: string): Promise<ValueGroupsBody> {
  return wake(() =>
    call<ValueGroupsBody>(`/value-groups/${encodeURIComponent(id)}`, { method: "DELETE" }),
  );
}

export function suggestGroups(): Promise<ValueGroupsBody> {
  return wake(() =>
    call<ValueGroupsBody>("/value-groups/suggest", {
      method: "POST",
      body: JSON.stringify(FIELD),
    }),
  );
}

// ── The words ──────────────────────────────────────────────────────────────

export const VALUE_GROUPS_TITLE = "Group values";
export const VALUE_GROUPS_NOTE =
  "Some lead sources mean the same thing. Put them into one group, and the filters, the totals and the chat count the group as one source.";
export const SUGGEST_LABEL = "Suggest groups";
export const SUGGESTIONS_HEADING = "Suggestions";
export const SUGGESTIONS_NOTE = "A suggestion changes no count until you use it.";
export const USE_LABEL = "Use this group";
export const DISMISS_LABEL = "Dismiss";
export const GROUPS_HEADING = "Groups";
export const NO_GROUPS = "No groups yet. Make one from a lead source below.";
export const VALUES_HEADING = "Not in a group";
export const NO_VALUES = "No lead has a source yet. The sources of your leads show here.";
export const ALL_GROUPED = "Each lead source is in a group.";
export const ADD_PROMPT = "Add to a group";
export const RENAME_LABEL = "Rename";
export const DELETE_LABEL = "Delete group";
export const NO_SUGGESTION = "No two lead sources look the same.";
/** The longest name of a group. The server holds the same number. */
export const GROUP_NAME_MAX = 60;
/** The rows of "Not in a group" before "Show all". */
export const VALUES_SHOWN = 30;

/** "1 lead" or "11 leads". */
export function leadsText(count: number): string {
  return `${count.toLocaleString("en-US")} ${count === 1 ? "lead" : "leads"}`;
}

/** What "Suggest groups" found, from the suggestions before and after it. */
export function suggestedText(before: ValueGroupsBody | undefined, after: ValueGroupsBody): string {
  const known = new Set(proposed(before).map((g) => g.id));
  const made = proposed(after).filter((g) => !known.has(g.id)).length;
  if (made === 0) return NO_SUGGESTION;
  return made === 1 ? "1 new suggestion" : `${made} new suggestions`;
}

export function proposed(body: ValueGroupsBody | null | undefined): ValueGroup[] {
  return (body?.groups ?? []).filter((g) => g.state === "proposed");
}

export function approved(body: ValueGroupsBody | null | undefined): ValueGroup[] {
  return (body?.groups ?? []).filter((g) => g.state === "approved");
}

/** The choice of a value that makes a group with the name of the value. */
export const NEW_GROUP = "new";

/** Where a value can go: each group, then a new one. */
export function groupChoices(
  groups: readonly ValueGroup[],
  value: string,
): Array<{ value: string; label: string; hint?: string }> {
  return [
    ...groups.map((g) => ({ value: g.id, label: g.label, hint: leadsText(g.records) })),
    { value: NEW_GROUP, label: "New group", hint: value.length > 24 ? `${value.slice(0, 23)}…` : value },
  ];
}

// ── The writes, each with its Undo ─────────────────────────────────────────
//
// An Undo runs the opposite write through the same routes, as each other CRM
// settings card does. Each write is one row of the Change history.

export type GroupWrites = {
  createGroup: typeof createGroup;
  patchGroup: typeof patchGroup;
  deleteGroup: typeof deleteGroup;
};

/** One group that a write makes and an Undo removes, or the other way round. */
function onOff(
  api: GroupWrites,
  group: { label: string; values: string[]; state: GroupState },
  id: string | null,
) {
  let live = id;
  return {
    on: async () => {
      if (live !== null) return;
      const body = await api.createGroup(group.label, group.values, group.state);
      live = body.groups.find((g) => g.label === group.label)?.id ?? null;
    },
    off: async () => {
      if (live === null) return;
      await api.deleteGroup(live);
      live = null;
    },
  };
}

export function makeSpec(api: GroupWrites, label: string, values: string[]): ActionSpec<void> {
  const { on, off } = onOff(api, { label, values, state: "approved" }, null);
  return keepInScope({
    write: on,
    undo: { label: `made the group "${label}"`, undo: off, redo: on },
    failure: "Could not make the group. Try again.",
  });
}

/** Delete a group, or dismiss a suggestion. */
export function removeSpec(api: GroupWrites, group: ValueGroup): ActionSpec<void> {
  const { on, off } = onOff(
    api,
    { label: group.label, values: group.values.map((v) => v.value), state: group.state },
    group.id,
  );
  const word = group.state === "proposed" ? "dismissed" : "deleted";
  return keepInScope({
    write: off,
    undo: { label: `${word} the group "${group.label}"`, undo: on, redo: off },
    failure: "Could not delete the group. Try again.",
  });
}

/** A change of one group: `forward` now, and `back` on Undo. */
export function changeSpec(
  api: GroupWrites,
  group: Pick<ValueGroup, "id" | "label">,
  forward: GroupPatch,
  back: GroupPatch,
): ActionSpec<void> {
  const put = (body: GroupPatch) => async () => {
    await api.patchGroup(group.id, body);
  };
  return keepInScope({
    write: put(forward),
    undo: { label: `changed the group "${group.label}"`, undo: put(back), redo: put(forward) },
    failure: "Could not change the group. Try again.",
  });
}

export function renameSpec(api: GroupWrites, group: ValueGroup, label: string): ActionSpec<void> {
  return changeSpec(api, group, { label }, { label: group.label });
}

export function addSpec(api: GroupWrites, group: ValueGroup, value: string): ActionSpec<void> {
  return changeSpec(api, group, { add: [value] }, { remove: [value] });
}

export function takeOutSpec(api: GroupWrites, group: ValueGroup, value: string): ActionSpec<void> {
  return changeSpec(api, group, { remove: [value] }, { add: [value] });
}

export function approveSpec(api: GroupWrites, group: ValueGroup): ActionSpec<void> {
  return changeSpec(api, group, { state: "approved" }, { state: "proposed" });
}

// ── The filter of the leads ────────────────────────────────────────────────

/** The key of the filter: `custom.lead_source` on the wire, `cf.lead_source` in the URL. */
export const LEAD_SOURCE = "lead_source";

/**
 * The value that the filter sends for a name. The URL and the list read a
 * comma as "or", and the server reads each mark of a name as a space. So a
 * name with a comma goes with a space in its place.
 */
export function filterValue(name: string): string {
  return name.replace(/,/g, " ").replace(/\s+/g, " ").trim();
}

/**
 * The lead source as a field of the filter bar: each approved group, then each
 * value outside the approved groups. With no answer yet, it has no choice.
 */
export function leadSourceDef(answer: ValueGroupsBody | null | undefined): FieldDef {
  const body = answer ?? EMPTY_BODY;
  const names = [
    ...approved(body).map((g) => g.label),
    ...[...body.values, ...proposed(body).flatMap((g) => g.values)]
      .filter((v) => v.records > 0)
      .sort((a, b) => b.records - a.records || a.value.localeCompare(b.value))
      .map((v) => v.value),
  ];
  const options = new Map(names.map((name) => [filterValue(name), name]));
  options.delete("");
  return {
    key: LEAD_SOURCE,
    label: body.label,
    type: "select",
    options: [...options].map(([value, label]) => ({ value, label })),
    position: 0,
    visible: true,
    source: "native",
    api_name: null,
  };
}

/**
 * The lead source as a filter, for the leads only, while the groups are on.
 * With no choice it hides, unless the view filters by it already: then the
 * chip needs its name.
 */
export function leadSourceFilters(
  entity: EntitySlug | null,
  groups: { on: boolean; body: ValueGroupsBody | null },
  view: Pick<CrmView, "custom">,
): CustomFilter[] {
  if (!groups.on || entity !== "leads") return [];
  const def = leadSourceDef(groups.body);
  const asked = (view.custom[LEAD_SOURCE] ?? []).length > 0;
  return (def.options ?? []).length > 0 || asked ? [{ def, kind: "options" }] : [];
}

/**
 * The definitions that check the filters of a view (`pruneFilters`), with the
 * lead source while the groups are on. Off, the filter is dropped, as each
 * filter that the gateway would refuse.
 */
export function withLeadSource(
  entity: EntitySlug | null,
  defs: FieldDef[] | null,
  on: boolean,
): FieldDef[] | null {
  if (!on || entity !== "leads" || defs === null || defs.some((d) => d.key === LEAD_SOURCE)) {
    return defs;
  }
  return [...defs, leadSourceDef(null)];
}

const EMPTY_BODY: ValueGroupsBody = {
  ...FIELD,
  label: "Lead source",
  groups: [],
  values: [],
  more: 0,
  can_edit: false,
  can_suggest: false,
};
