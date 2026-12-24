/**
 * The places where an agent can start (FORGE-W3, `metorite_forge.md` §11.4).
 *
 * The server makes each name (`place` on `GET /agent-access/connections`).
 * These pure helpers print it, in the server's order. FORGE-W5 (the agent
 * block of the task card) imports them too, so no screen makes a name of its
 * own. A name is display text: a start sends `connection_id` and nothing else.
 *
 * An old gateway sends no `place`. Then a row reads as the client name and the
 * day of its sign-in, and every row is offered.
 */

import { agentHost, type AgentConnection, type AgentPlace } from "@/app/integrations/lib/agents";

/** What a screen prints for one place. */
export interface PlaceView {
  /** The id to send as `connection_id`. */
  id: string;
  name: string;
  detail: string | null;
  /** "Starts right away", "Waits until you open it", "Not connected since 8 Dec". */
  startsText: string | null;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** `21 Nov 2026` from an ISO stamp, or "" when it does not parse. Not locale bound. */
export function signInDay(iso: string | null | undefined): string {
  const at = new Date(iso ?? "");
  if (Number.isNaN(at.getTime())) return "";
  return `${at.getUTCDate()} ${MONTHS[at.getUTCMonth()]} ${at.getUTCFullYear()}`;
}

/** The place of a row: the server's, or the old-gateway reading. */
export function placeOf(row: AgentConnection): PlaceView {
  const place: AgentPlace | null | undefined = row.place;
  if (place && typeof place.name === "string" && place.name.trim()) {
    return {
      id: row.id,
      name: place.name,
      detail: place.detail ?? null,
      startsText: place.starts_text || null,
    };
  }
  const day = signInDay(row.created_at);
  const host = agentHost(row);
  return { id: row.id, name: day ? `${host}, signed in ${day}` : host, detail: null, startsText: null };
}

/**
 * The rows to offer, in the server's order. A row with `offer` false stays out.
 * A row with no `place` (an old gateway) stays in, in the order it came.
 */
export function offeredPlaces(rows: readonly AgentConnection[] | null | undefined): AgentConnection[] {
  const kept = (rows ?? []).filter((row) => row.place?.offer !== false);
  const ranked = kept.map((row, index) => ({ row, index }));
  ranked.sort((a, b) => {
    const x = a.row.place?.order;
    const y = b.row.place?.order;
    if (typeof x === "number" && typeof y === "number" && x !== y) return x - y;
    return a.index - b.index;
  });
  return ranked.map((entry) => entry.row);
}

/** One line for a picker option: the name, then what is known of the place. */
export function placeLine(view: PlaceView): string {
  return [view.name, view.detail, view.startsText].filter(Boolean).join(" · ");
}
