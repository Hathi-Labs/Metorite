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
  /** The values outside each group that deals hold. Empty without `deals=1`. Absent: a gateway before this list. */
  deal_values?: ValueCount[];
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

/** The same read with `deal_values`, which costs a read of the deals. Only the Funnel asks for it. */
export const VALUE_GROUPS_DEALS_KEY = `${VALUE_GROUPS_KEY}:deals`;

export function readValueGroups(deals = false): Promise<ValueGroupsBody> {
  return call<ValueGroupsBody>(`/value-groups?entity=leads&field=lead_source${deals ? "&deals=1" : ""}`);
}

/** Each write wakes every CRM read, whatever the answer was. */
async function wake<T>(run: () => Promise<T>): Promise<T> {
  try {
    return await run();
  } finally {
    invalidate("crm:");
  }
}

export function createGroup(label: string, values: string[]): Promise<ValueGroupsBody> {
  return wake(() =>
    call<ValueGroupsBody>("/value-groups", {
      method: "POST",
      body: JSON.stringify({ ...FIELD, label, values }),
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

/** Bring back a group that was deleted, or a suggestion that was dismissed. It
 *  keeps its id, so a saved view that names it counts it again. */
export function restoreGroup(id: string): Promise<ValueGroupsBody> {
  return wake(() =>
    call<ValueGroupsBody>(`/value-groups/${encodeURIComponent(id)}/restore`, { method: "POST" }),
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
//
// A group keeps its id for life: a delete and its Undo move one group. A saved
// view holds that id, so it finds the group again.

export type GroupWrites = {
  createGroup: typeof createGroup;
  patchGroup: typeof patchGroup;
  deleteGroup: typeof deleteGroup;
  restoreGroup: typeof restoreGroup;
};

/** One group that a write makes and an Undo removes, or the other way round.
 *  With no id yet, `make` gives it. */
function onOff(api: GroupWrites, id: string | null, make: () => Promise<string | null>) {
  let known = id;
  let live = id !== null;
  return {
    on: async () => {
      if (live) return;
      if (known === null) known = await make();
      else await api.restoreGroup(known);
      live = known !== null;
    },
    off: async () => {
      if (!live || known === null) return;
      await api.deleteGroup(known);
      live = false;
    },
  };
}

export function makeSpec(api: GroupWrites, label: string, values: string[]): ActionSpec<void> {
  const { on, off } = onOff(api, null, async () => {
    const body = await api.createGroup(label, values);
    return body.groups.find((g) => g.label === label)?.id ?? null;
  });
  return keepInScope({
    write: on,
    undo: { label: `made the group "${label}"`, undo: off, redo: on },
    failure: "Could not make the group. Try again.",
  });
}

/** Delete a group, or dismiss a suggestion. */
export function removeSpec(api: GroupWrites, group: ValueGroup): ActionSpec<void> {
  const { on, off } = onOff(api, group.id, async () => null);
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

// The URL, the list and a saved view hold a token and never a name alone. A
// name can change, and then a saved view would count other leads with no word
// about it. The server reads the same two tokens (`crm_sync/value_groups.py`).
//
//   group:<id>:<name>   the group with that id, under each name
//   value:<value>       one source, in each spelling, and never a group

const GROUP_TOKEN = /^group:([0-9a-f-]+):(.*)$/;
const VALUE_TOKEN = "value:";
/** A group of a saved view that is gone, or that waits for an admin again. */
const GONE = " (no longer a group)";

/** A name as a token holds it: the URL and the list read a comma as "or". */
function wordOf(name: string): string {
  return name.replace(/,/g, " ").replace(/\s+/g, " ").trim();
}

export function groupToken(group: Pick<ValueGroup, "id" | "label">): string {
  return `group:${group.id}:${wordOf(group.label)}`;
}

export function valueToken(value: string): string {
  return `${VALUE_TOKEN}${wordOf(value)}`;
}

/** The id of the group that a filter value names, and the word that it shows. */
export function readToken(item: string): { id: string | null; word: string } {
  const group = GROUP_TOKEN.exec(item);
  if (group) return { id: group[1], word: group[2] };
  return { id: null, word: item.startsWith(VALUE_TOKEN) ? item.slice(VALUE_TOKEN.length) : item };
}

/**
 * The lead source as a field of the filter bar: each approved group, then each
 * value outside the approved groups. With no answer yet, it has no choice.
 *
 * `asked` is the filter of the view. A choice that it holds keeps the spelling
 * of the view, so the tick and "Update view" hold after a rename. A value that
 * is no choice now stays in the list and says why, so no filter goes silent.
 */
export function leadSourceDef(
  answer: ValueGroupsBody | null | undefined,
  asked: readonly string[] = [],
): FieldDef {
  const body = answer ?? EMPTY_BODY;
  const groups = approved(body);
  const same = (a: string, b: string) => wordOf(a).toLowerCase() === wordOf(b).toLowerCase();
  const left = new Set(asked);
  /** The spelling of the view for a choice, or the token of the choice. */
  const spelled = (token: string, match: (item: string) => boolean) => {
    const held = [...left].find(match);
    if (held !== undefined) left.delete(held);
    return held ?? token;
  };
  const isGroup = (g: ValueGroup) => (item: string) => {
    const { id, word } = readToken(item);
    return id === null ? !item.startsWith(VALUE_TOKEN) && same(word, g.label) : id === g.id;
  };
  const options = groups.map((g) => ({ value: spelled(groupToken(g), isGroup(g)), label: g.label }));
  const values = [...body.values, ...proposed(body).flatMap((g) => g.values)]
    .filter((v) => v.records > 0 && wordOf(v.value) !== "")
    .sort((a, b) => b.records - a.records || a.value.localeCompare(b.value));
  for (const { value } of values) {
    const isValue = (item: string) => {
      const { id, word } = readToken(item);
      return id === null && same(word, value);
    };
    options.push({ value: spelled(valueToken(value), isValue), label: value });
  }
  for (const item of left) {
    const { id, word } = readToken(item);
    const now = groups.find((g) => g.id === id)?.label;
    const gone = id !== null && now === undefined && answer ? GONE : "";
    options.push({ value: item, label: now ?? `${word}${gone}` });
  }
  return {
    key: LEAD_SOURCE,
    label: body.label,
    type: "select",
    options,
    position: 0,
    visible: true,
    source: "native",
    api_name: null,
  };
}

/**
 * The choices of the source picker of the Funnel (CRX 4d, task 6059): "All
 * sources", the approved groups, then each lead source outside them. Null with
 * no list, so the screen keeps its text box. A picked choice that is gone stays
 * in the list and says why. `deals` is a funnel of deals: the sources that only
 * deals hold, such as the one of a deal form, are choices of it too.
 */
export function sourceChoices(
  answer: ValueGroupsBody | null,
  picked: string,
  deals = false,
): Array<{ value: string; label: string; group?: string }> | null {
  const seen = new Set((answer?.values ?? []).filter((v) => v.records > 0).map((v) => wordOf(v.value).toLowerCase()));
  const extra = deals ? (answer?.deal_values ?? []).filter((v) => !seen.has(wordOf(v.value).toLowerCase())) : [];
  const body = answer && extra.length > 0 ? { ...answer, values: [...answer.values, ...extra] } : answer;
  const isToken = GROUP_TOKEN.test(picked) || picked.startsWith(VALUE_TOKEN);
  const found =
    (leadSourceDef(body, isToken ? [picked] : []).options ?? []) as Array<{ value: string; label: string }>;
  if (found.length === 0) return null;
  const rows = found.map(({ value, label }) => ({
    value, label, group: readToken(value).id === null ? "Lead sources" : "Groups",
  }));
  // A heading says something only when there are two kinds.
  const both = rows.some((r) => r.group === "Groups");
  return [
    { value: "", label: "All sources" },
    ...rows.filter((r) => r.group === "Groups"),
    ...rows.filter((r) => r.group !== "Groups").map((r) => (both ? r : { value: r.value, label: r.label })),
  ];
}

/**
 * The lead source as a filter, for the leads only, while the groups are on.
 * With no choice it hides, unless the view filters by it already: then the
 * chip needs its name. It hides too when a custom field has the key
 * `lead_source`, as `withLeadSource` does.
 */
export function leadSourceFilters(
  entity: EntitySlug | null,
  groups: { on: boolean; body: ValueGroupsBody | null },
  view: Pick<CrmView, "custom">,
  defs?: readonly Pick<FieldDef, "key">[] | null,
): CustomFilter[] {
  if (!groups.on || entity !== "leads") return [];
  // A custom field with this key has a filter of its own. Two chips would
  // read one key twice, so the bar keeps that one.
  if (defs?.some((d) => d.key === LEAD_SOURCE)) return [];
  const def = leadSourceDef(groups.body, view.custom[LEAD_SOURCE]);
  return (def.options ?? []).length > 0 ? [{ def, kind: "options" }] : [];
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
