// ── Pipeline settings: reordering and the rules a row must satisfy ────────
//
// The grids in components/PipelineSettings.tsx are composition; everything
// server-shaped is here and unit-tested, the same split the rest of this app
// keeps (specs/crm_app.md §5, WS-26f f2).
//
// Two things live here and nowhere else:
//
//   1. **What a drag-reorder actually sends.** The admin API has no bulk
//      reorder — it has a per-row PATCH — so a drop is renumbered here and
//      issued as one PATCH per row that MOVED. Sending every row would write
//      six statements to move one lane, and sending none would leave the grid
//      showing an order the server never heard about.
//   2. **The client half of D-CRM-10.** The gateway is the boundary and 422s a
//      contradiction (`admin.py::_validate_status`); this is the courtesy that
//      says so before the request, because "422" in a toast is not an answer
//      to "why can I not save this row".

import { orderLanes, REQUIREABLE_FIELDS } from "./board";
import { humanizeKey } from "./connect";
import type { StageMetadataReport, Status, StatusKind, StatusType } from "./types";

/** Lanes are numbered in tens so a lane can be inserted between two by hand. */
export const POSITION_STEP = 10;

export type Reorderable = { id: string; position: number };

/** The PATCH a reordered row needs: `{position}` on `/statuses/{kind}/{id}`. */
export type PositionPatch = { id: string; position: number };

/**
 * Move one item, returning a new array. Out-of-range indices are no-ops rather
 * than errors: an HTML5 drop can report an index for a row that has since been
 * re-rendered, and dropping a card should never blank a grid.
 */
export function moveItem<T>(items: T[], from: number, to: number): T[] {
  if (
    from === to ||
    from < 0 ||
    to < 0 ||
    from >= items.length ||
    to >= items.length
  ) {
    return items;
  }
  const next = [...items];
  const [moved] = next.splice(from, 1);
  next.splice(to, 0, moved);
  return next;
}

/**
 * The plain words of a stage type (CRM-U6). A settings row and the board-order
 * strip show these. The raw value (`on_hold`) is for the wire only.
 */
export const STATUS_TYPE_LABELS: Record<StatusType, string> = {
  open: "Open",
  ongoing: "In progress",
  on_hold: "On hold",
  won: "Won",
  lost: "Lost",
};

/** Positions for a whole list, in tens, from its current order. */
export function renumber<T extends Reorderable>(items: T[]): T[] {
  return items.map((item, index) => ({
    ...item,
    position: (index + 1) * POSITION_STEP,
  }));
}

/**
 * A drop: the list as it should look, and the PATCHes that make it true.
 *
 * Only rows whose position actually changed are patched. Moving the last lane
 * up by one renumbers everything below it — that is the point of renumbering —
 * but the two lanes above it are untouched and must not be written.
 */
export function reorder<T extends Reorderable>(
  items: T[],
  from: number,
  to: number
): { items: T[]; patches: PositionPatch[] } {
  const moved = moveItem(items, from, to);
  const renumbered = renumber(moved);
  const before = new Map(items.map((item) => [item.id, item.position]));
  return {
    items: renumbered,
    patches: renumbered
      .filter((item) => before.get(item.id) !== item.position)
      .map((item) => ({ id: item.id, position: item.position })),
  };
}

/**
 * Did the close-date backfill actually run for this report?
 *
 * Two independent conditions, deliberately ANDed. The gateway leaves
 * `closed_at` **absent** unless it opened the database (the D-CRM-11 stop and
 * every unavailable outcome return before it does), and the outcome says the
 * same thing a second way. Either alone would be enough today; together they
 * mean a future server that starts sending a zeroed section on a stop still
 * cannot make this UI print "0 close dates missing" about data nobody read.
 */
export function backfillRan(
  report: Pick<StageMetadataReport, "outcome" | "closed_at">
): boolean {
  if (report.closed_at === null || report.closed_at === undefined) return false;
  return report.outcome === "dry_run" || report.outcome === "applied";
}

/**
 * Issue every patch. Collect the failures. Never stop at the first one.
 *
 * A reorder is N writes to ONE column, and abandoning it partway is worse than
 * either the old order or the new one: the rows already written hold their new
 * numbers and the rest hold their old ones, so the grid ends up with duplicate
 * positions — a state the lanes on screen cannot show and the next drag
 * compounds. Every patch is therefore attempted and the failures are reported
 * together, with the re-read that follows showing whatever the server actually
 * holds.
 *
 * Serial rather than `Promise.all` for the same reason it always was: these are
 * N writes to the same table and a race is not a better failure mode.
 */
export async function applyPatches(
  patches: PositionPatch[],
  send: (patch: PositionPatch) => Promise<unknown>
): Promise<string[]> {
  const failures: string[] = [];
  for (const patch of patches) {
    try {
      await send(patch);
    } catch (err) {
      failures.push(err instanceof Error ? err.message : String(err));
    }
  }
  return failures;
}

/**
 * What a partly-applied reorder says.
 *
 * It names the arithmetic (how many of how many) and then the one thing the
 * reader needs to act on: the list shows the saved order, not theirs. A bare
 * "request failed" next to a grid that re-read into a third order is how
 * somebody drags again and makes it worse.
 */
export function reorderFailureMessage(
  failures: string[],
  total: number
): string {
  return (
    `${failures.length} of ${total} lanes could not be reordered. The list shows ` +
    `the saved order, not the one you dropped. ${failures[0]}`
  );
}

// ── D-CRM-10, client side ─────────────────────────────────────────────────

/** Mirrors `routes/crm/admin.py::CLAMPED_PROBABILITY`. */
export const CLAMPED_PROBABILITY: Partial<Record<StatusType, number>> = {
  won: 100,
  lost: 0,
};

export type StatusDraft = {
  name: string;
  type: StatusType;
  color?: string;
  /** The win chance in percent. Both kinds carry it since migration 288. */
  probability?: number | null;
  /** Deal statuses only (WS-26h) — entry requirements. */
  required_fields?: string[];
  /** Deal statuses only (WS-26h) — rot threshold; null/undefined = never. */
  max_dwell_days?: number | null;
};

/**
 * Why this row cannot be saved, or null.
 *
 * Deliberately returns the SAME rule the gateway enforces rather than a
 * looser one: a client check that permitted something the server refuses
 * turns a rule into an intermittent bug, and one that refused something the
 * server allows is a feature nobody can reach. It is not a boundary — the
 * gateway re-checks every PATCH — it is the sentence that explains the 422
 * before it happens.
 */
export function validateStatusDraft(
  draft: StatusDraft,
  kind: "deal" | "lead",
  needs?: readonly string[],
  held: readonly string[] = []
): string | null {
  if (!draft.name.trim()) return "A status needs a name.";

  // An emptied win chance box means "take the column default", which is 0 —
  // the same value the server would land on, so it is judged as 0 here too.
  const probability = draft.probability ?? 0;
  if (!Number.isFinite(probability) || probability < 0 || probability > 100) {
    // The rule of the gateway (admin.py::_validate_status), in the words of
    // the screen: the box is "Win chance" (CRM-U17a).
    return `A win chance is a percentage: ${probability} is outside 0-100.`;
  }
  const pinned = CLAMPED_PROBABILITY[draft.type];
  if (pinned !== undefined && probability !== pinned) {
    return (
      `A ${STATUS_TYPE_LABELS[draft.type]} stage always forecasts ${pinned}%. ` +
      `This one would be left at ${probability}%. Set the win chance to ${pinned}%, ` +
      `or give the stage a different type.`
    );
  }

  // CRX 9d: on `CRM_STAGE_RULES_ORGS`, `needs` is what the Needs picker offers,
  // for a deal stage and a lead status. Off it, the list of the deal fields.
  // A name that the stage holds already (`held`) always passes this check, so
  // the client refuses no save for a rule that the form does not show, such as
  // a `custom.<key>` after the flag goes off, or one whose field did not load
  // yet. The gateway takes such a held name back as it is
  // (`admin._validate_required_fields`, `held`). A new unknown name is refused.
  const allowed: readonly string[] = [...(needs ?? REQUIREABLE_FIELDS), ...held];
  if (needs && kind !== "deal") return unknownNeeds(draft, allowed);

  // The two checks below are for deal stages. A lead status has neither.
  if (kind !== "deal") return null;

  // WS-26h. Same division of labour as the clamp above: the gateway is the
  // boundary and re-checks every PATCH, and this is the sentence that explains
  // the 422 before it happens.
  const unknown = (draft.required_fields ?? []).filter((field) => !allowed.includes(field));
  if (unknown.length > 0) {
    const names = unknown.map((field) => humanizeKey(field)).join(", ");
    return `${names} cannot be required on a stage.`;
  }

  const dwell = draft.max_dwell_days;
  if (dwell !== null && dwell !== undefined) {
    if (!Number.isInteger(dwell) || dwell < 1 || dwell > 32767) {
      // The rule of the gateway (admin.py::_validate_max_dwell_days), in the
      // words of the screen (CRM-U17a).
      return (
        "The days a deal may stay is a whole number from 1 to 32767, or empty " +
        `for a stage that never warns: ${dwell} is neither.`
      );
    }
  }
  return null;
}

/** CRX 9d: the needs of a lead status that the picker does not offer, or null. */
function unknownNeeds(draft: StatusDraft, allowed: readonly string[]): string | null {
  const unknown = (draft.required_fields ?? []).filter((field) => !allowed.includes(field));
  if (unknown.length === 0) return null;
  return `${unknown.map((field) => humanizeKey(field)).join(", ")} cannot be required on a stage.`;
}

/**
 * The box list of the deal fields, off `CRM_STAGE_RULES_ORGS` (WS-26h): the
 * names after a tick of `field`. The boxes come in the order of the allowlist.
 * A held name that no box shows (a `custom.<key>` stored on the flag) stays
 * at the end, unchanged: a tick never deletes a rule that the form cannot show.
 */
export function toggleRequirement(value: readonly string[], field: string): string[] {
  const on = value.includes(field);
  const shown = REQUIREABLE_FIELDS.filter((name) => (name === field ? !on : value.includes(name)));
  const hidden = value.filter((name) => !(REQUIREABLE_FIELDS as readonly string[]).includes(name));
  return [...shown, ...hidden];
}

/**
 * The save of the Edit dialog of a stage (CRM-U11): the reason to refuse, or
 * the PATCH of only what moved. `needs` is what the Needs picker offers
 * (CRX 9d), or undefined off the flag. The names that the stage holds always
 * pass, so a rename keeps each stored rule as it is.
 */
export function planStatusEdit(
  kind: "deal" | "lead",
  status: Status,
  draft: Status,
  needs?: readonly string[]
): { invalid: string } | { patch: Record<string, unknown> } {
  const pinned = CLAMPED_PROBABILITY[draft.type];
  const invalid = validateStatusDraft(
    {
      name: draft.name,
      type: draft.type,
      probability: pinned ?? draft.probability,
      color: draft.color,
      required_fields: draft.required_fields,
      max_dwell_days: draft.max_dwell_days,
    },
    kind,
    needs,
    status.required_fields ?? []
  );
  if (invalid) return { invalid };
  // Only what moved. `type` and `probability` are judged TOGETHER by the
  // server's clamp, so an unchanged one is never sent with a changed one.
  const patch = changedFields(
    status as unknown as Record<string, unknown>,
    draft as unknown as Record<string, unknown>
  );
  if (typeof patch.name === "string") patch.name = patch.name.trim();
  return { patch };
}

/** The lost-reason grid's one rule. */
export function validateLostReasonDraft(label: string): string | null {
  return label.trim() ? null : "A lost reason needs a label.";
}

/**
 * The fields a PATCH should carry — only what actually changed.
 *
 * A PATCH that resends every field is not merely wasteful here: `type` and
 * `probability` are judged TOGETHER by the clamp, so resending an unchanged
 * `probability` alongside a changed `type` is the difference between a 422
 * the editor caused and one the data did.
 *
 * ⚠️ Arrays are compared by CONTENT (WS-26h's `required_fields`). Identity
 * would report every re-render of a row as a change, because a checkbox that
 * toggles a field on and back off leaves a new array holding the old contents
 * — and a grid whose Save button never goes quiet is a grid nobody trusts.
 */
export function changedFields<T extends Record<string, unknown>>(
  before: T,
  after: T
): Partial<T> {
  const out: Partial<T> = {};
  for (const key of Object.keys(after) as (keyof T)[]) {
    if (!sameValue(before[key], after[key])) out[key] = after[key];
  }
  return out;
}

function sameValue(before: unknown, after: unknown): boolean {
  if (Array.isArray(before) && Array.isArray(after)) {
    // Order-sensitive on purpose: `required_fields` is stored as written and
    // the blocked-move 422 lists it in that order, so a reorder IS a change.
    return (
      before.length === after.length &&
      before.every((item, index) => item === after[index])
    );
  }
  return before === after;
}

// ── The Mirror editor (WS-53 CRM-C3, crm_platform.md §20.6 item 14) ────────
//
// In Mirror mode Zoho owns the source values of a stage, and Metorite keeps an
// overlay beside them that the sync never writes (D95). The gateway takes only
// the overlay fields there and answers 409 for any other field, so the editor
// sends only these.

/** The overlay fields a Mirror admin edits on one row, by kind. */
export const OVERLAY_FIELDS: Record<StatusKind, readonly string[]> = {
  deal: ["hidden", "ui_probability", "ui_color", "max_dwell_days"],
  lead: ["hidden", "ui_probability", "ui_color"],
};

/** What changed in the overlay of one row. Only these fields. */
export function overlayPatch(
  kind: StatusKind,
  before: Record<string, unknown>,
  after: Record<string, unknown>
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const key of OVERLAY_FIELDS[kind]) {
    const was = before[key] ?? null;
    const now = after[key] ?? null;
    if (!sameValue(was, now)) out[key] = now;
  }
  return out;
}

/**
 * "Reset to Zoho" on a row: the Metorite probability and colour go, so the
 * Zoho values apply again. `hidden` and `max_dwell_days` stay. Both kinds
 * carry a probability since migration 288.
 */
export function resetToSource(kind: StatusKind): Record<string, null> {
  void kind;
  return { ui_probability: null, ui_color: null };
}

/** True when the row carries a Metorite value that "Reset to Zoho" clears. */
export function hasOverlay(kind: StatusKind, status: Record<string, unknown>): boolean {
  return Object.keys(resetToSource(kind)).some((key) => status[key] != null);
}

/** A Metorite win chance: empty (the Zoho value applies) or a whole 0 to 100. */
export function validateOverlayProbability(value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  if (!Number.isInteger(value) || value < 0 || value > 100) {
    return "A win chance is a whole number from 0 to 100, or empty for the Zoho value.";
  }
  return null;
}

/** The ids the order route takes after one drag: every row, in the new order. */
export function orderAfterDrop<T extends { id: string }>(
  rows: T[],
  from: number,
  to: number
): string[] | null {
  const moved = moveItem(rows, from, to);
  return moved === rows ? null : moved.map((row) => row.id);
}

// ── CRM-U11: the stage list is the board (D137, crm_platform.md §20.15) ───

/**
 * A part order, merged into the full order (CRM-U11 item 5).
 *
 * The order route takes every id of the kind. With two pipelines the stage
 * list shows a part of them. The ids of the part take their own slots of the
 * full order, in their new order, and each other id keeps its slot. An id of
 * the part that the full order does not hold is dropped, and a repeated id
 * counts once, so each id of `fullIds` comes back once.
 */
export function mergePartOrder(
  fullIds: readonly string[],
  partIds: readonly string[]
): string[] {
  const known = new Set(fullIds);
  const queue = [...new Set(partIds)].filter((id) => known.has(id));
  const inPart = new Set(queue);
  let next = 0;
  return fullIds.map((id) => (inPart.has(id) ? queue[next++] : id));
}

/**
 * The full order after one move in the list on screen, or null when nothing
 * moved. `shownIds` is the list in its order, and `fullIds` is every id of
 * the kind in the current order.
 */
export function orderAfterMove(
  fullIds: readonly string[],
  shownIds: readonly string[],
  from: number,
  to: number
): string[] | null {
  const shown = [...shownIds];
  const moved = moveItem(shown, from, to);
  return moved === shown ? null : mergePartOrder(fullIds, moved);
}

/**
 * Every id of a Native kind with a new stage before the first won or lost
 * stage (D137 rule 4). The create route puts a new stage at the end, so the
 * order route then moves it. Null when no won or lost stage exists, because
 * the end is already the right place.
 */
export function orderWithNewStage(
  statuses: readonly Status[],
  addedId: string
): string[] | null {
  const ordered = orderLanes(
    statuses
      .filter((status) => status.id !== addedId)
      .map((status) => ({ status, pipeline_position: null })),
    "native"
  ).map(({ status }) => status);
  const at = ordered.findIndex((status) => status.type === "won" || status.type === "lost");
  if (at < 0) return null;
  const ids = ordered.map((status) => status.id);
  ids.splice(at, 0, addedId);
  return ids;
}

// ── CRM-C1: the drafts of the settings rows ───────────────────────────────

/** The state of the first read of the vocabulary (CRM-U17a): stages, statuses, lost reasons. */
export type VocabularyState = "loading" | "loaded" | "failed";

/**
 * What a vocabulary card draws. Rows win: a list that holds rows shows them,
 * even when a later re-read failed. An empty list is "loading" until the first
 * read lands, "failed" after a failed read, and "empty" only after a read that
 * returned no rows. So "No stages yet" never shows on a slow network.
 */
export function vocabularyShows(
  state: VocabularyState,
  count: number
): "rows" | "loading" | "failed" | "empty" {
  if (count > 0) return "rows";
  if (state === "loading") return "loading";
  if (state === "failed") return "failed";
  return "empty";
}

/**
 * An unsaved edit of one settings row, kept in the CRM store (CRM-C1
 * review). A section change unmounts the rows, and the store keeps the edit,
 * so the member can come back and save it.
 */
export type SettingsDraft = { base: unknown; value: unknown };

/**
 * What a row shows: its draft, or the served value.
 *
 * A draft holds the served value it was typed over. A re-read brings a new
 * value, and then the draft no longer applies. The rows worked this way
 * before CRM-C1: the server's answer is the truth.
 */
export function draftOf<T>(draft: SettingsDraft | undefined, served: T): T {
  return draft && draft.base === served ? (draft.value as T) : served;
}
