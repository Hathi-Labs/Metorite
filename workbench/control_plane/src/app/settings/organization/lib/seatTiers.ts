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

import type { SeatPlan } from "@/app/settings/billing/lib/seats";
import { brandFor } from "@/lib/brand";

import {
  isCorePlan,
  isSeated,
  type SeatOverviewPayload,
  type SeatRow,
  type SeatTier,
  type TierChange,
} from "./seatRoster";
import { WAITS_LABEL } from "./seatWaiting";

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

/**
 * The row with the TIER seat only, for each question of this tab: seated or not,
 * Release or Assign, and the tally. Else "Release" could free the Aroh seat of a
 * member, because the plans of a member come in slug order. With one tier the row
 * stays as it is.
 */
export function tierRow(row: SeatRow, tiers: readonly SeatTier[]): SeatRow {
  if (!isTiered(tiers)) return row;
  const tier = tierOf(row, tiers);
  return { ...row, seats: tier ? [tier.plan_slug] : [] };
}

/** The product name of the app that this seat opens, or null when it is no app seat. */
function appName(slug: string): string | null {
  return slug === "aroh" ? brandFor("aroh").product_name : null;
}

/**
 * The words of the badge on a row. An app seat is named: "Unassigned · Aroh" with
 * tiers. With one tier, "Seated · Aroh", or "Aroh" for a member with that seat only.
 */
export function seatBadge(row: SeatRow, tiers: readonly SeatTier[], waits = false): string {
  // SGN-7: a person who waits has no main seat, and "Unassigned" hides why.
  const none = waits ? WAITS_LABEL : "Unassigned";
  if (!isTiered(tiers)) {
    if (!isSeated(row)) return none;
    const apps = row.seats.flatMap((s) => appName(s) ?? []);
    const main = apps.length < row.seats.length ? ["Seated"] : waits ? [none] : [];
    return [...main, ...apps].join(" · ");
  }
  const tier = tierOf(row, tiers);
  const more = row.seats
    .filter((s) => s !== tier?.plan_slug)
    .map((s) => appName(s) ?? s);
  return [tier?.display_name ?? none, ...more].join(" · ");
}

/**
 * The words of the button that frees `slug`. The Console lets an admin free an app
 * seat from this tab, so the button says it: "Release" alone reads as the main seat.
 */
export function releaseLabel(slug: string | undefined): string {
  const app = appName(slug ?? "");
  return app ? `Release ${app}` : "Release";
}

/** The change that waits for this member. Emails match with no regard to case. */
export function changeFor(row: SeatRow, changes: readonly TierChange[]): TierChange | null {
  const email = row.email.toLowerCase();
  return changes.find((c) => c.member_email.toLowerCase() === email) ?? null;
}

/**
 * What a move to a higher tier says before the click. There is no confirm step,
 * so it warns that the way back is not always immediate.
 */
export const APPLIES_NOW =
  "Applies now. A move back down waits for the end of the paid period, if paid time is left.";

/**
 * What a move to a lower tier says before the click. The tab does not know the
 * end of the paid period, so it names both cases. The answer then says which.
 */
export const APPLIES_LATER =
  "Applies at the end of the paid period, or now if no paid time is left.";

/**
 * A higher tier with no free seat on the page. The count can be old, so the
 * pick stays possible and the Console has the final word.
 */
export const FULL_NOW = "No free seat now. The move works only when a seat is free.";

/** A lower tier with no free seat. It needs one only when the move applies. */
export const FULL_LATER = `${APPLIES_LATER} It needs a free seat then, and none is free now.`;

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
  plans: readonly SeatPlan[],
): SelectOption[] {
  const present = tierOf(row, tiers);
  if (!canManage || !present || !isTiered(tiers)) return [];
  if (row.status === "suspended" || row.status === "removed") return [];
  const full = (slug: string) => plans.find((p) => p.plan_slug === slug)?.available === 0;
  return tiers
    .filter((t) => t.plan_slug !== present.plan_slug && t.plan_slug !== change?.to_tier)
    .map((t) => ({
      value: t.plan_slug,
      label: t.display_name,
      description:
        t.rank > present.rank
          ? full(t.plan_slug) ? FULL_NOW : APPLIES_NOW
          : full(t.plan_slug) ? FULL_LATER : APPLIES_LATER,
    }));
}

/** The day of an ISO time in the words and the zone of the member. */
export type DayText = (iso: string) => string;

/** The day of a time, or null when the text is not a time. */
function dayOf(iso: string | null | undefined, day: DayText): string | null {
  return iso && !Number.isNaN(Date.parse(iso)) ? day(iso) : null;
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
  day: DayText,
  nowMs: number,
): string {
  const name = change.to_name || planName(change.to_tier, tiers);
  const at = dayOf(change.effective_at, day);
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

/** What a seat write says to the admin: the result, or the reason it did not work. */
export type SeatWords =
  | { kind: "done"; text: string }
  | { kind: "problem"; text: string };

/** The Console's 403 for a locked organization, in the words of an admin. */
export function lockedOrg(who: string): string {
  return (
    `This organization is locked, so the seat of ${who} did not change. ` +
    "Open Billing to see the subscription."
  );
}

/** An answer that does not say whether the write happened, or no answer. */
export function notConfirmed(who: string): string {
  return `The seat service did not confirm the change for ${who}. Check the row, then try again.`;
}

/** The refusal of a seat door, or null when the door said yes. */
function refusal(status: number, body: unknown, who: string): string | null {
  const verdict = interpretSeatAction(status, body);
  if (verdict.kind === "ok") return null;
  // The Console's own sentence, from the Console's own numbers.
  if (verdict.kind === "cap") return `No new seat for ${who}. ${buyMoreMessage(verdict.buyMore)}`;
  if (status >= 500) return notConfirmed(who);
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (status === 403 && typeof detail === "string" && detail.includes("seats are locked")) {
    return lockedOrg(who);
  }
  // `no_seat`, `member_inactive` and `seat_changed` carry a whole sentence.
  const said = (detail as { message?: unknown } | null | undefined)?.message;
  if (typeof said === "string") return said;
  // `interpretSeatAction` has words for a text detail and for `holds_another_tier`.
  const reason = (detail as { reason?: unknown } | null | undefined)?.reason;
  return typeof detail === "string" || reason === "holds_another_tier"
    ? verdict.message
    : `The seat of ${who} did not change. Try again.`;
}

/**
 * The sentence for a waiting change that this write replaced or dropped.
 *
 * The answer of the Console does not name the old change, so `before` is what
 * the tab knew. "No longer waits" is true also when somebody else cancelled it.
 */
function dropped(before: TierChange | null, now: string | null, tiers: readonly SeatTier[]): string {
  if (!before || before.to_tier === now) return "";
  return ` The move to ${before.to_name || planName(before.to_tier, tiers)} no longer waits.`;
}

/** The words after `POST /seats/tier`. The answer of the server decides them. */
export function tierWriteWords(
  status: number,
  body: unknown,
  who: string,
  tiers: readonly SeatTier[],
  day: DayText,
  before: TierChange | null,
): SeatWords {
  const problem = refusal(status, body, who);
  if (problem) return { kind: "problem", text: problem };
  const said = (body ?? {}) as {
    changed?: boolean;
    from_tier?: string;
    seat_tier?: string;
    effective_at?: string | null;
    blocked?: boolean;
  };
  const to = planName(said.seat_tier ?? "", tiers);
  const from = planName(said.from_tier ?? "", tiers);
  // An answer that names no tier says nothing that the tab can repeat.
  if (!to || !from) return { kind: "problem", text: notConfirmed(who) };
  const at = dayOf(said.effective_at, day);
  const waits = said.blocked === true || at !== null;
  const drop = dropped(before, waits ? (said.seat_tier ?? null) : null, tiers);
  let text = `${who} stays on ${from}.`;
  if (said.changed) text = `${who} is now on ${to}.`;
  else if (said.blocked) text = `${who} keeps ${from} until a ${to} seat is free.`;
  else if (at) text = `${who} keeps ${from} until ${at}, and then moves to ${to}.`;
  return { kind: "done", text: text + drop };
}

/** The words after `POST /seats/tier/cancel`. */
export function cancelWriteWords(status: number, body: unknown, who: string): SeatWords {
  const problem = refusal(status, body, who);
  if (problem) return { kind: "problem", text: problem };
  return (body as { cancelled?: unknown } | null)?.cancelled === true
    ? { kind: "done", text: `The change is cancelled. ${who} keeps the present tier.` }
    : { kind: "done", text: `No change was waiting for ${who}.` };
}

/** The words after `POST /seats/assign`. */
export function assignWriteWords(status: number, body: unknown, who: string): SeatWords {
  const problem = refusal(status, body, who);
  return problem
    ? { kind: "problem", text: problem }
    : { kind: "done", text: `${who} now holds a seat.` };
}

/**
 * The words after `POST /seats/release`.
 *
 * The tab offers "Assign seat" only when the plan on offer is not the Core one
 * (`canOfferSeat`), so only then may it promise that. A released TIER comes back
 * at the next sign-in: `_member_seat_tier` takes the tier of an invite that
 * nobody used yet, else the lowest one, and only when a seat of it is free.
 */
export function releaseWriteWords(
  status: number,
  body: unknown,
  who: string,
  slug: string,
  offered: string,
  tiers: readonly SeatTier[],
  before: TierChange | null,
): SeatWords {
  const problem = refusal(status, body, who);
  if (problem) return { kind: "problem", text: problem };
  const isTier = tiers.some((t) => t.plan_slug === slug);
  const app = appName(slug);
  const named = app ?? (isTier ? planName(slug, tiers) : null);
  const name = named ? `${named} ` : "";
  if ((body as { released?: unknown } | null)?.released === false) {
    // They can hold another tier now, so the words promise nothing.
    return { kind: "done", text: `${who} held no ${name}seat any more, so nothing changed.` };
  }
  const free = `${who} holds no ${name}seat now.`;
  let next = "They stay on the roster.";
  // The tab assigns no app seat, so it promises none.
  if (app) next = "They stay on the roster.";
  else if (!isCorePlan(offered)) next = "They stay on the roster and can be reassigned.";
  else if (isTier) {
    // Which tier it is depends on an invite, so the words do not name one.
    next = "If a seat is free, the next sign-in can take one.";
  }
  return { kind: "done", text: `${free} ${next}${isTier ? dropped(before, null, tiers) : ""}` };
}
