/**
 * The look of a CRM record on a map (CRX 11d, moved here by STU-MAPS MAPS-1b-i, task 6256).
 *
 * The CRM Map layout (`app/crm/components/MapLayout.tsx`) and the map card of the chat
 * (`components/maps/MapToolCard.tsx`) both draw CRM records. They read these rules from ONE
 * place, so a pin has the same colour and the same hollow ring in both (the owner's ask "the
 * CRM look", 2026-12-13). Each rule is pure and imports no engine.
 *
 * Fence: `records.test.ts`, which holds the CRM layout and the card to these exports.
 */
import type { MapColorBy } from "./types";

/** The record types of the CRM, as the gateway names them. */
export const RECORD_ENTITIES = ["deals", "leads", "contacts", "organizations"] as const;
export type RecordEntity = (typeof RECORD_ENTITIES)[number];

export function isRecordEntity(value: unknown): value is RecordEntity {
  return typeof value === "string" && (RECORD_ENTITIES as readonly string[]).includes(value);
}

/**
 * The key of `props` that colours a pin, and how: the stage type of leads and deals through
 * `statusAccent.ts`, else the owner through `categorical`, by the rank of the owner (`rankSlot`).
 */
export function colorOf(entity: RecordEntity): MapColorBy & { key: "kind" | "ownerRank"; scale: "status" | "rank"; fallback?: "owner" } {
  return entity === "leads" || entity === "deals" ? { key: "kind", scale: "status" } : { key: "ownerRank", scale: "rank", fallback: "owner" };
}

/**
 * Is a point exact? Each point of the product is the middle of an area, and a PIN code is the
 * finest area that we hold (the gateway fills `pin` only from a PIN). A point of a city, a state or
 * a country is approximate, and so is a point with no stated precision. One rule, here: the pin, the
 * card and the in-view list all read it.
 */
export function isApproximate(precision: string | null | undefined): boolean {
  return precision !== "pin";
}
