/**
 * What the Seat assignments tab shows after each read (PLN-5a).
 *
 * Owning spec: `project-docs/specs/seat_plans.md` §5.
 *
 * After the first good read, the rows stay. A write reads everything again, and
 * a failed read then says nothing about the write. So the tab keeps the rows it
 * has, marks them `stale`, and still shows what the write answered.
 */
import type { Member as BillingMember } from "@/app/settings/billing/lib/manage";
import type { SeatPlan } from "@/app/settings/billing/lib/seats";

import {
  readSeatOverview,
  type SeatOverviewPayload,
  type SeatPlaneRead,
  type SeatTier,
  type TierChange,
} from "./seatRoster";
import { readSeatTiers } from "./seatTiers";

/** The rows of one good read. */
export interface SeatData {
  plans: SeatPlan[];
  billing: BillingMember[];
  tiers: SeatTier[];
  changes: TierChange[];
  /** When the read came back. A waiting change is due, or not, against this. */
  readAt: number;
}

/** One answer of `GET /api/org/seats`. `data` is there only when it is ready. */
export interface SeatRead {
  state: SeatPlaneRead;
  data: SeatData | null;
}

export interface SeatPlane {
  /** `ready` draws the rows. Each other state draws its notice. */
  view: SeatPlaneRead | "loading";
  data: SeatData | null;
  /** The rows are from an older read, because the newest one failed. */
  stale: boolean;
}

export const FIRST_LOAD: SeatPlane = { view: "loading", data: null, stale: false };

/** The rows of a ready payload. Each list is guarded, so a bad 2xx never crashes the page. */
export function seatData(payload: unknown, readAt: number): SeatData {
  const body = payload as SeatOverviewPayload | null;
  const { plans, members } = readSeatOverview(body);
  return { plans, billing: members, ...readSeatTiers(body), readAt };
}

/**
 * The tab after a read.
 *
 * `error` and `unconfigured` are failures, so rows that are there stay.
 * `restricted` and `ambiguous` are answers: the Console says that this account
 * may not see the seats, so the rows go and the notice says why.
 */
export function afterRead(now: SeatPlane, read: SeatRead): SeatPlane {
  if (read.state === "ready" && read.data) {
    return { view: "ready", data: read.data, stale: false };
  }
  if (now.data && (read.state === "error" || read.state === "unconfigured")) {
    return { view: "ready", data: now.data, stale: true };
  }
  return { view: read.state, data: null, stale: false };
}

/** What the focus rule needs to know of a control. */
export interface RowControl {
  /** The act of the control: `move`, `cancel`, `release` or `assign`. */
  act: string | undefined;
  disabled: boolean;
}

/**
 * The control of a row that takes the focus back after a write.
 *
 * The same act when the row still offers it, else the first control that works,
 * else -1: the row itself. So a change of "Change tier" to "Cancel change" never
 * sends the focus to the top of the page.
 */
export function controlAfterWrite(controls: readonly RowControl[], act: string): number {
  const same = controls.findIndex((c) => c.act === act && !c.disabled);
  return same >= 0 ? same : controls.findIndex((c) => !c.disabled);
}
