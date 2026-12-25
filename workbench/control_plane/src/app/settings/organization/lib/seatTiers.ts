/**
 * The seat tiers on the Seat assignments tab (PLN-5a).
 *
 * Owning spec: `project-docs/specs/seat_plans.md` §5 and §11.2.
 *
 * The Console decides each fact here: which tiers the organization holds, when
 * a change applies, and whether a tier is full. This module turns those facts
 * into words and controls. It computes no seat count, as `seatRoster.ts` says.
 *
 * ⚠️ **With one tier, the tab looks as it did before tiers.** Every function
 * here gives the old answer when `tiers` holds fewer than two rows. That also
 * covers a Console that is older than this tab and sends neither new field.
 */

import type { SelectOption } from "@/components/ui/SelectButton";
import {
  buyMoreMessage,
  interpretSeatAction,
} from "@/app/settings/billing/lib/manage";

import {
  isSeated,
  type SeatOverviewPayload,
  type SeatRow,
  type SeatTier,
  type TierChange,
} from "./seatRoster";

/** The two tier lists of the overview. A missing or malformed list is empty. */
export function readSeatTiers(payload: SeatOverviewPayload | null): {
  tiers: SeatTier[];
  changes: TierChange[];
} {
  return {
    tiers: Array.isArray(payload?.tiers) ? payload.tiers : [],
    changes: Array.isArray(payload?.tier_changes) ? payload.tier_changes : [],
  };
}

/** Whether the tab talks about tiers at all. */
export function isTiered(tiers: readonly SeatTier[]): boolean {
  return tiers.length > 1;
}

/** The name of a plan for a person: "Standard", not `core`. A slug when it is no tier. */
export function planName(slug: string, tiers: readonly SeatTier[]): string {
  return tiers.find((t) => t.plan_slug === slug)?.display_name ?? slug;
}

/** The tier that this member holds, or null. The database allows only one. */
export function tierOf(row: SeatRow, tiers: readonly SeatTier[]): SeatTier | null {
  return tiers.find((t) => row.seats.includes(t.plan_slug)) ?? null;
}

/** The words of the badge on a row. */
export function seatBadge(row: SeatRow, tiers: readonly SeatTier[]): string {
  if (!isSeated(row)) return "Unassigned";
  return (isTiered(tiers) && tierOf(row, tiers)?.display_name) || "Seated";
}

/** The change that waits for this member. Emails match with no regard to case. */
export function changeFor(row: SeatRow, changes: readonly TierChange[]): TierChange | null {
  const email = row.email.toLowerCase();
  return changes.find((c) => c.member_email.toLowerCase() === email) ?? null;
}

/** What a move to a higher tier says before the click. */
export const APPLIES_NOW = "Applies now.";

/**
 * What a move to a lower tier says before the click. The tab does not know the
 * end of the paid period, so it names both cases. The answer then says which.
 */
export const APPLIES_LATER =
  "Applies at the end of the paid period, or now if no paid time is left.";

/**
 * The tiers that this row may move to. An empty list draws no control.
 *
 * It is a courtesy, not the rule. The Console refuses an inactive member, a
 * member with no seat and an actor who may not do it. It leaves out the tier
 * that already waits, because a second request for it changes nothing.
 */
export function tierOptions(
  row: SeatRow,
  tiers: readonly SeatTier[],
  change: TierChange | null,
  canManage: boolean,
): SelectOption[] {
  const present = tierOf(row, tiers);
  if (!canManage || !present || !isTiered(tiers)) return [];
  if (row.status === "suspended" || row.status === "removed") return [];
  return tiers
    .filter((t) => t.plan_slug !== present.plan_slug && t.plan_slug !== change?.to_tier)
    .map((t) => ({
      value: t.plan_slug,
      label: t.display_name,
      description: t.rank > present.rank ? APPLIES_NOW : APPLIES_LATER,
    }));
}

/** A time in the words of the member, or null when the text is not a time. */
export type WhenText = (ms: number) => string;

function timeText(iso: string | null | undefined, when: WhenText): string | null {
  const ms = iso ? Date.parse(iso) : Number.NaN;
  return Number.isNaN(ms) ? null : when(ms);
}

/**
 * The name of the tier that a change goes to. A change can go to a tier that
 * the organization has no seat of, and then the read has no name for it.
 */
function targetName(slug: string, tiers: readonly SeatTier[]): string {
  return tiers.find((t) => t.plan_slug === slug)?.display_name ?? "a lower tier";
}

/**
 * The line on a row whose change waits.
 *
 * Three states. The date is ahead. The date has passed and the tier is full
 * (`blocked`). The date has passed and nothing is full: the Console applies it
 * on its next pass, or the organization is locked. The line then says only that
 * the move is due.
 */
export function waitingLine(
  change: TierChange,
  tiers: readonly SeatTier[],
  when: WhenText,
  nowMs: number,
): string {
  const name = targetName(change.to_tier, tiers);
  const at = timeText(change.effective_at, when);
  if (change.blocked) {
    const since = at ? `, due since ${at}` : "";
    return `Moves to ${name}${since}. Waits for a free seat.`;
  }
  if (!at) return `Moves to ${name} at the end of the paid period.`;
  return Date.parse(change.effective_at) <= nowMs
    ? `Due to move to ${name} since ${at}.`
    : `Moves to ${name} on ${at}.`;
}

/** The body of `/api/billing/seats/tier`. The session names the actor (R11). */
export function tierBody(memberEmail: string, seatTier: string) {
  return { member_email: memberEmail, seat_tier: seatTier };
}

/** The body of `/api/billing/seats/tier/cancel`. */
export function cancelTierBody(memberEmail: string) {
  return { member_email: memberEmail };
}

/** What a tier write says to the admin: the result, or the reason it did not work. */
export type TierWriteWords =
  | { kind: "done"; text: string }
  | { kind: "problem"; text: string };

/** The Console's 403 for a locked organization, in the words of an admin. */
export const LOCKED_ORG =
  "This organization is locked, so its seats cannot change now. Nothing changed. " +
  "Open Billing to see the subscription.";

/** An answer that does not say whether the write happened. */
export const NOT_CONFIRMED =
  "The seat service did not confirm the change. Check the tier on this page, then try again.";

/** The refusal of a tier door, or null when the door said yes. */
function refusal(status: number, body: unknown): string | null {
  const verdict = interpretSeatAction(status, body);
  if (verdict.kind === "ok") return null;
  // The Console's own sentence, from the Console's own numbers.
  if (verdict.kind === "cap") return buyMoreMessage(verdict.buyMore);
  if (status >= 500) return NOT_CONFIRMED;
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (status === 403 && typeof detail === "string" && detail.includes("seats are locked")) {
    return LOCKED_ORG;
  }
  // `no_seat`, `member_inactive` and `seat_changed` carry a whole sentence.
  const said = (detail as { message?: unknown } | null | undefined)?.message;
  if (typeof said === "string") return said;
  return typeof detail === "string" ? verdict.message : "The seat did not change. Try again.";
}

/** The words after `POST /seats/tier`. The answer of the server decides them. */
export function tierWriteWords(
  status: number,
  body: unknown,
  who: string,
  tiers: readonly SeatTier[],
  when: WhenText,
): TierWriteWords {
  const problem = refusal(status, body);
  if (problem) return { kind: "problem", text: problem };
  const said = (body ?? {}) as {
    changed?: boolean;
    from_tier?: string;
    seat_tier?: string;
    effective_at?: string | null;
    blocked?: boolean;
  };
  const to = targetName(said.seat_tier ?? "", tiers);
  if (said.changed) return { kind: "done", text: `${who} is now on ${to}.` };
  const from = planName(said.from_tier ?? "", tiers) || "the present tier";
  if (said.blocked) {
    return { kind: "done", text: `${who} keeps ${from} until a ${to} seat is free.` };
  }
  const at = timeText(said.effective_at, when);
  if (at) {
    return { kind: "done", text: `${who} keeps ${from} until ${at}, and then moves to ${to}.` };
  }
  return { kind: "done", text: `${who} stays on ${from}.` };
}

/** The words after `POST /seats/tier/cancel`. */
export function cancelWriteWords(status: number, body: unknown, who: string): TierWriteWords {
  const problem = refusal(status, body);
  if (problem) return { kind: "problem", text: problem };
  return (body as { cancelled?: unknown } | null)?.cancelled === true
    ? { kind: "done", text: `The change is cancelled. ${who} keeps the present tier.` }
    : { kind: "done", text: `No change was waiting for ${who}.` };
}
