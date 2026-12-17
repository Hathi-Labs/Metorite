// ── A board that a member can shape (CRM-X8b, task 4602) ───────────────────
//
// Three choices of one member, for the Deals board and the Leads board:
//
// - the fields of a card,
// - the lanes that are folded to a narrow strip,
// - the won and the lost stages at the end (CRM tidy 3a). Off by default,
//   because D137 holds: the board shows the columns in the order of the
//   settings list. A member can turn it on.
//
// This browser keeps the choices for each member and organization, with the
// key shape of `emptyStages.ts`, `nextActivity.ts` and `boardRail.ts`. No
// request and no table holds them.
//
// ⚠️ Nothing here adds money. Each figure on the board is one figure that the
// gateway gave for one stage. The only sum is the count of the deals.
//
// Pure, so the rules have tests without a browser. The store is injected, and
// every read and write is in a try/catch: a blocked store loses the choice and
// nothing else.

import type { MetaChip } from "@/lib/taskCard";

import { isRetired, localStore, visibleLanes, type RetiredFlags } from "./emptyStages";
import { fieldText, formatField, pickable, type FieldDef } from "./fields";
import { shortDate } from "./format";
import type { StatusType } from "./types";

/** The boards that a member can shape. */
export type BoardEntity = "deals" | "leads";

export type BoardShape = {
  /** The fields on a card, or null for the standard fields. */
  cardFields: string[] | null;
  /** The ids of the folded lanes. */
  folded: string[];
  /**
   * Draw the won and the lost stages apart, at the end, in one narrow lane
   * (CRM tidy 3a). Off by default (D137). Only the board reads it: the lists,
   * the reports and the settings keep the saved order.
   */
  closedAtEnd: boolean;
  /** The stages of that lane that show their deals. */
  openClosed: string[];
  /**
   * Draw the conversion strip above the board (CRX 4e). Off by default. Only an
   * org on `CRM_FUNNEL_ORGS` is offered the choice.
   */
  conversionStrip: boolean;
};

export const DEFAULT_SHAPE: BoardShape = {
  cardFields: null,
  folded: [],
  closedAtEnd: false,
  openClosed: [],
  conversionStrip: false,
};

/** The key prefix. `<entity>:<email>|<organizationId>` follows it. */
export const BOARD_SHAPE_PREFIX = "metorite:crm:board-shape:";

type Store = Pick<Storage, "getItem" | "setItem">;

/** The key of one member's choices for one board, or null with no member. */
export function boardShapeKey(
  scope: string | null | undefined,
  entity: BoardEntity
): string | null {
  if (!scope || !scope.includes("|")) return null;
  return `${BOARD_SHAPE_PREFIX}${entity}:${scope}`;
}

function ids(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/** The member's stored choices. A bad value reads as the default. Never throws. */
export function readBoardShape(
  scope: string | null | undefined,
  entity: BoardEntity,
  store: Store | null = localStore()
): BoardShape {
  const key = boardShapeKey(scope, entity);
  if (!key || !store) return DEFAULT_SHAPE;
  try {
    const raw = store.getItem(key);
    if (!raw) return DEFAULT_SHAPE;
    const saved = JSON.parse(raw) as (Partial<Record<keyof BoardShape, unknown>> & { mergeClosed?: unknown }) | null;
    if (!saved || typeof saved !== "object") return DEFAULT_SHAPE;
    return {
      cardFields: Array.isArray(saved.cardFields) ? ids(saved.cardFields) : null,
      folded: ids(saved.folded),
      // `mergeClosed` of CRM-X8b is the same choice, so it still counts.
      closedAtEnd: saved.closedAtEnd === true || saved.mergeClosed === true,
      openClosed: ids(saved.openClosed),
      conversionStrip: saved.conversionStrip === true,
    };
  } catch {
    return DEFAULT_SHAPE;
  }
}

/** Keep the member's choices. Never throws. */
export function writeBoardShape(
  scope: string | null | undefined,
  entity: BoardEntity,
  shape: BoardShape,
  store: Store | null = localStore()
): void {
  const key = boardShapeKey(scope, entity);
  if (!key || !store) return;
  try {
    store.setItem(key, JSON.stringify(shape));
  } catch {
    // Private window or blocked site data: the choices last for this visit.
  }
}

/** The list with `id` added, or with `id` taken out. */
export function toggleId(list: readonly string[], id: string): string[] {
  return list.includes(id) ? list.filter((v) => v !== id) : [...list, id];
}

// ── The fields of a card ──────────────────────────────────────────────────

export type CardFieldChoice = {
  key: string;
  label: string;
  /** On a card before the member chooses. */
  standard: boolean;
};

/**
 * The built-in fields of a card, in the order of the card. The name of a
 * record is not here, because each card shows it. The standard fields are the
 * card that the board drew before CRM-X8b.
 */
export const CARD_FIELDS: Record<BoardEntity, readonly CardFieldChoice[]> = {
  deals: [
    { key: "company", label: "Company", standard: true },
    { key: "next", label: "Next activity", standard: true },
    { key: "amount", label: "Amount", standard: true },
    { key: "stage_age", label: "Time in stage", standard: true },
    { key: "owner", label: "Owner", standard: true },
    { key: "close_date", label: "Closing date", standard: false },
    { key: "next_step", label: "Next step note", standard: false },
  ],
  leads: [
    { key: "company", label: "Company", standard: true },
    { key: "next", label: "Next activity", standard: true },
    { key: "source", label: "Lead source", standard: true },
    { key: "owner", label: "Owner", standard: true },
    { key: "email", label: "Email", standard: false },
    { key: "phone", label: "Phone", standard: false },
  ],
};

/** The largest count of custom fields on one card. A card stays a card. */
export const MAX_CARD_CUSTOM = 4;

const CUSTOM_PREFIX = "custom:";

/** The stored key of one custom field. */
export function customCardKey(key: string): string {
  return `${CUSTOM_PREFIX}${key}`;
}

/** The keys on a card: the member's list, or the standard fields. */
export function shownCardFields(
  entity: BoardEntity,
  stored: readonly string[] | null,
  defs: FieldDef[] | null | undefined = null
): ReadonlySet<string> {
  const keys = stored ?? CARD_FIELDS[entity].filter((f) => f.standard).map((f) => f.key);
  if (!defs) return new Set(keys);
  // A retired field that comes back must not lift the card above the limit.
  // The first live custom fields of the list stay, in the order of the list.
  const live = new Set(pickable(defs).map((d) => customCardKey(d.key)));
  let liveCount = 0;
  return new Set(
    keys.filter((k) => {
      if (!live.has(k)) return true;
      liveCount += 1;
      return liveCount <= MAX_CARD_CUSTOM;
    })
  );
}

/** How many custom fields that still exist are on the card. */
export function chosenCustomCount(
  stored: readonly string[] | null,
  defs: FieldDef[] | null | undefined
): number {
  const chosen = new Set(stored ?? []);
  return pickable(defs).filter((d) => chosen.has(customCardKey(d.key))).length;
}

/**
 * The member's list after one box changed. A custom field above the limit
 * changes nothing. A retired field takes no place in the limit.
 */
export function toggleCardField(
  entity: BoardEntity,
  stored: readonly string[] | null,
  key: string,
  defs: FieldDef[] | null | undefined = null
): string[] {
  const now = [...shownCardFields(entity, stored, defs)];
  const adds = !now.includes(key);
  if (adds && key.startsWith(CUSTOM_PREFIX) && chosenCustomCount(now, defs) >= MAX_CARD_CUSTOM) {
    return now;
  }
  return toggleId(now, key);
}

export type CardFact = { key: string; text: string };

type CardRow = {
  expected_close_date?: string | null;
  next_step?: string | null;
  email?: string | null;
  phone?: string | null;
  custom?: Record<string, unknown> | null;
};

/**
 * The extra lines of one card, from the fields that the member added. A field
 * with no value draws no line. `detail` is the company line of the card, so an
 * email that is already there is not written twice.
 */
export function cardFacts(
  row: CardRow,
  fields: ReadonlySet<string>,
  defs: FieldDef[] | null | undefined,
  detail: string | null | undefined = null
): CardFact[] {
  const facts: CardFact[] = [];
  const add = (key: string, text: string | null | undefined) => {
    if (text && text.trim()) facts.push({ key, text: text.trim() });
  };
  if (fields.has("close_date") && row.expected_close_date) {
    add("close_date", `Closes ${shortDate(row.expected_close_date)}`);
  }
  if (fields.has("next_step") && row.next_step) add("next_step", `Next step: ${row.next_step}`);
  if (fields.has("email") && row.email !== detail) add("email", row.email);
  if (fields.has("phone")) add("phone", row.phone);
  // A retired field and a hidden field are not in `pickable`, so a stored
  // choice of one draws nothing.
  for (const def of pickable(defs)) {
    const key = customCardKey(def.key);
    if (!fields.has(key)) continue;
    const value = formatField(def, row.custom?.[def.key]);
    if (value.kind !== "empty") add(key, `${def.label}: ${fieldText(value)}`);
  }
  return facts;
}

/**
 * The next-activity chip of a card. An overdue step is a warning, so it shows
 * even when the member took "Next activity" off the card. The red edge of the
 * card is then never the only sign (`DESIGN_SYSTEM.md` §7).
 */
export function cardNextChip(
  chip: MetaChip | null,
  fields: ReadonlySet<string>
): MetaChip | null {
  if (!chip) return null;
  return fields.has("next") || chip.tone === "danger" ? chip : null;
}

// ── The won and lost lane ─────────────────────────────────────────────────

/** True for a stage that closes a deal. "On hold" does not close one. */
export function isClosedStage(type: StatusType | string | null | undefined): boolean {
  return type === "won" || type === "lost";
}

type ShapeLane = {
  count: number;
  status: RetiredFlags & { id: string; type: StatusType };
};

/**
 * The lanes that the board gets. This is `visibleLanes`, with one more rule.
 * With `keepClosed`, each won and lost stage stays, with or without a deal.
 * Its row in the closed lane is then still a place to drop a card. A retired
 * stage keeps the CRM-C3 rule: it shows only with deals in it.
 */
export function shownLanes<T extends ShapeLane>(
  lanes: readonly T[],
  showEmpty: boolean,
  keepClosed: boolean
): T[] {
  const visible = new Set(visibleLanes(lanes, showEmpty));
  // With nothing else to show, the closed stages would be the whole board and
  // would hide the "N empty stages are hidden" hint. No deal can move then, so
  // the board stays as it is without the merge.
  if (visible.size === 0) return [];
  return lanes.filter(
    (lane) =>
      visible.has(lane) ||
      (keepClosed && isClosedStage(lane.status.type) && !isRetired(lane.status))
  );
}

/**
 * Does the board draw the closed stages apart? Only when the member asked
 * (D137: the saved order is the default).
 */
export function groupsClosed(shape: Pick<BoardShape, "closedAtEnd"> | null | undefined): boolean {
  return shape?.closedAtEnd === true;
}

/**
 * The lanes of the pipeline, and the stages of the closed lane: each won stage,
 * then each lost stage. Each group keeps the order of the board.
 */
export function splitClosed<T extends ShapeLane>(
  lanes: readonly T[]
): { open: T[]; closed: T[] } {
  return {
    open: lanes.filter((lane) => !isClosedStage(lane.status.type)),
    closed: [
      ...lanes.filter((lane) => lane.status.type === "won"),
      ...lanes.filter((lane) => lane.status.type === "lost"),
    ],
  };
}
