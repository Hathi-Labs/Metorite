// The seat tiers on the customer page (PLN-5b, task 6842).
//
// Owning spec: `project-docs/specs/seat_plans.md` §5 and §11.2. The customer's
// own seat tab (PLN-5a) holds the same rules and nearly the same words. The two
// apps never import from each other, so each one has its own copy.
//
// The Console decides each fact: which tiers the organization holds, when a
// change applies, and whether a tier is full. This module turns those facts
// into words and requests. It computes no seat count.
//
// ⚠️ **With one tier, the page looks as it did before tiers.** `isTiered` is
// the one question. It is false too for a Console that is older than this page
// and sends neither list.

import { formatDay, readMembers, type CatalogPlan, type MemberRow, type SeatRow } from "./format";
import { brand, productName } from "./brand";
import { CORE_PLAN, planLabel, refusalReason, seatAnswer, type SeatAnswer } from "./seatAssign";

export type SeatTier = { plan_slug: string; display_name: string; rank: number };

/** A seat tier that an operator may set a count for. The catalog may not sell it yet. */
export type TierOffer = SeatTier & { on_sale: boolean };

/** A tier change that waits. `blocked`: the time has come and the tier is full. */
export type TierChange = {
  member_email: string;
  to_tier: string;
  to_name: string;
  effective_at: string;
  blocked: boolean;
};

/** The seats of one organization, from one `GET /billing/summary`. */
export type SeatPicture = {
  seats: SeatRow[];
  members: MemberRow[];
  tiers: SeatTier[];
  changes: TierChange[];
  /** Every seat tier, for "Seat count" only. Empty from an older Console. */
  offers: TierOffer[];
  /** When the read came back. A waiting change is due, or not, against this. */
  readAt: number;
};

/** What the page shows. `stale`: the newest read failed, and the rows are older. */
export type SeatPlane = { picture: SeatPicture; stale: boolean };

// ── The read ───────────────────────────────────────────────────────────────

/**
 * Read the picture off a `/billing/summary` body, or null when it holds no
 * roster. A bad row is dropped, so one bad row never blanks the page.
 */
export function readSeatPicture(body: unknown, readAt: number): SeatPicture | null {
  const raw = body as Record<string, unknown> | null;
  if (!raw || !Array.isArray(raw.members) || !Array.isArray(raw.seats)) return null;
  const list = <T>(v: unknown, ok: (row: T) => boolean): T[] =>
    Array.isArray(v) ? (v as (T | null)[]).filter((r): r is T => r !== null && ok(r as T)) : [];
  return {
    seats: list<SeatRow>(raw.seats, (s) => typeof s.plan_slug === "string"),
    members: readMembers(raw),
    tiers: list<SeatTier>(
      raw.tiers,
      (t) => typeof t.plan_slug === "string" && typeof t.display_name === "string",
    ),
    changes: list<TierChange>(
      raw.tier_changes,
      (c) => typeof c.member_email === "string" && typeof c.to_tier === "string",
    ),
    offers: list<TierOffer>(
      raw.tier_offers,
      (t) => typeof t.plan_slug === "string" && typeof t.display_name === "string",
    ),
    readAt,
  };
}

/** The page after a read. A failed read says nothing, so the rows stay. */
export function afterRead(now: SeatPlane, picture: SeatPicture | null): SeatPlane {
  return picture ? { picture, stale: false } : { ...now, stale: true };
}

export const STALE = "Could not refresh. This list can be out of date.";

// ── Names ──────────────────────────────────────────────────────────────────

/** "Standard 8 / 9" for each plan, or "21 / 25 seats" for one. The counts are
 *  the Console's own, and nothing is added up here. */
export function seatLines(
  seats: readonly SeatRow[],
  tiers: readonly SeatTier[],
): { text: string; over: boolean }[] {
  const count = (s: SeatRow) => `${s.assigned} / ${s.purchased}`;
  if (seats.length === 1) return [{ text: `${count(seats[0])} seats`, over: seats[0].oversubscribed }];
  const named = isTiered(tiers) ? tiers : [];
  return seats.map((s) => ({ text: `${seatName(s.plan_slug, named)} ${count(s)}`, over: s.oversubscribed }));
}

/** Live seats of a plan that no row of the list holds. */
export type LostSeats = { plan_slug: string; count: number };

/**
 * The seats that are in use and belong to nobody on the list.
 *
 * 🔴 The roster comes from the memberships, and the count from the seats. A live
 * seat with no membership is on no row, but it is used and paid. Compare only
 * two halves of ONE read, or a new seat between two reads looks lost.
 */
export function lostSeats(seats: readonly SeatRow[], members: readonly MemberRow[]): LostSeats[] {
  return seats.flatMap((s) => {
    const count = s.assigned - members.filter((m) => m.seats.includes(s.plan_slug)).length;
    return count > 0 ? [{ plan_slug: s.plan_slug, count }] : [];
  });
}

/** "1 seat has no person", or null when each seat has one. */
export function lostWords(lost: readonly LostSeats[]): string | null {
  const n = lost.reduce((sum, l) => sum + l.count, 0);
  return n === 0 ? null : n === 1 ? "1 seat has no person" : `${n} seats have no person`;
}

/** The plans of "Release a seat": first each one with a lost seat, then the
 *  plans of the org. A lost seat can be on a plan that nobody sells now. */
export function releasePlans(
  plans: readonly CatalogPlan[],
  lost: readonly LostSeats[],
  tiers: readonly SeatTier[],
  product: string,
): { slug: string; name: string }[] {
  const known = plans.map((p) => ({ slug: p.slug, name: planText(p, tiers, product) }));
  const first = lost.map(
    (l) => known.find((k) => k.slug === l.plan_slug) ?? { slug: l.plan_slug, name: seatName(l.plan_slug, tiers) },
  );
  return [...first, ...known.filter((k) => !first.some((f) => f.slug === k.slug))];
}

/** Whether the page talks about tiers at all. */
export function isTiered(tiers: readonly SeatTier[]): boolean {
  return tiers.length > 1;
}

/**
 * The tiers with the names of this brand. On another brand than Metorite the
 * Core plan is the product (`planLabel`), so it keeps that name here.
 */
export function brandTiers(
  tiers: readonly SeatTier[],
  brandKey: string,
  product: string,
): SeatTier[] {
  return tiers.map((t) =>
    brandKey !== "metorite" && t.plan_slug === CORE_PLAN ? { ...t, display_name: product } : t,
  );
}

/** The tiers of a read, named for the brand of this console. */
export const namedTiers = (picture: SeatPicture | null): SeatTier[] =>
  brandTiers(picture?.tiers ?? [], brand().key, productName());

/** The plans of the "Seat count" list, named for the brand of this console. */
export const seatCountPlans = (plans: readonly CatalogPlan[], picture: SeatPicture | null): CountPlan[] =>
  countPlans(plans, picture?.offers ?? [], isTiered(picture?.tiers ?? []) ? namedTiers(picture) : [], productName());

/** The name of a plan for a person: "Standard", not `core`. A slug when it is no tier. */
export function tierName(slug: string, tiers: readonly SeatTier[]): string {
  return tiers.find((t) => t.plan_slug === slug)?.display_name ?? slug;
}

/** The name of a plan in a picker: the tier name when there are tiers, else `planLabel`. */
export function planText(plan: CatalogPlan, tiers: readonly SeatTier[], product: string): string {
  const tier = isTiered(tiers) ? tiers.find((t) => t.plan_slug === plan.slug) : undefined;
  return tier?.display_name ?? planLabel(plan, product);
}

/** One choice of the "Seat count" list. `offSale`: the catalog does not sell it. */
export type CountPlan = { slug: string; label: string; offSale: boolean };

/**
 * The plans of the "Seat count" list: the catalog, then each seat tier that it
 * does not hold. A pilot may hold a tier before it is on sale (§9.7). With no
 * catalog the list is empty, and the form says so, as before.
 */
export function countPlans(
  plans: readonly CatalogPlan[],
  offers: readonly TierOffer[],
  tiers: readonly SeatTier[],
  product: string,
): CountPlan[] {
  if (plans.length === 0) return [];
  const sold = plans.map((p) => ({
    slug: p.slug, label: planText(p, tiers, product), offSale: false,
  }));
  const more = offers
    .filter((t) => !plans.some((p) => p.slug === t.plan_slug))
    .map((t) => ({
      slug: t.plan_slug,
      label: t.on_sale === false ? `${t.display_name} (not on sale)` : t.display_name,
      offSale: t.on_sale === false,
    }));
  return [...sold, ...more];
}

function changeName(change: TierChange, tiers: readonly SeatTier[]): string {
  const known = tiers.find((t) => t.plan_slug === change.to_tier)?.display_name;
  return known || change.to_name || change.to_tier;
}

// ── One row ────────────────────────────────────────────────────────────────

/** The tier that this member holds, or null. The database allows only one. */
export function tierOf(m: MemberRow, tiers: readonly SeatTier[]): SeatTier | null {
  return tiers.find((t) => m.seats.includes(t.plan_slug)) ?? null;
}

/**
 * The member with the TIER seat only, for each question of this roster: seated
 * or not, Release or Assign, and the tally. An app seat (Aroh) is no seat here:
 * the "Aroh" tab frees it. With no tiers the row stays as it is.
 */
export function tierMember(m: MemberRow, tiers: readonly SeatTier[]): MemberRow {
  if (tiers.length === 0) return m;
  const tier = tierOf(m, tiers);
  return { ...m, seats: tier ? [tier.plan_slug] : [] };
}

/** The plans that hold a seat and are no tier. Any other slug shows as it is. */
const APP_NAMES: Record<string, string> = { aroh: "Aroh" };

function seatName(slug: string, tiers: readonly SeatTier[]): string {
  return Object.hasOwn(APP_NAMES, slug) ? APP_NAMES[slug] : tierName(slug, tiers);
}

/** The state of a row. The seats beside the tier, for example an app seat, follow it. */
export function seatText(m: MemberRow, tiers: readonly SeatTier[]): { main: string; more: string } {
  if (tiers.length === 0) {
    return {
      main: m.seats.length > 0 ? "Seated" : "Unassigned",
      more: m.seats.length > 1 ? m.seats.join(", ") : "",
    };
  }
  const tier = tierOf(m, tiers);
  return {
    main: tier?.display_name ?? "Unassigned",
    more: m.seats
      .filter((s) => s !== tier?.plan_slug)
      .map((s) => seatName(s, tiers))
      .join(", "),
  };
}

/** The change that waits for this member. Emails match with no regard to case. */
export function changeFor(m: MemberRow, changes: readonly TierChange[]): TierChange | null {
  const email = m.email.toLowerCase();
  return changes.find((c) => c.member_email.toLowerCase() === email) ?? null;
}

/** What a move to a higher tier says before the click. */
export const APPLIES_NOW =
  "Now. A move back waits for the paid period.";

/** What a move to a lower tier says before the click. The answer then says which case it was. */
export const APPLIES_LATER =
  "At the end of the paid period.";

/**
 * A higher tier with no free seat on the page. The count can be old, so the
 * pick stays possible and the Console has the final word.
 */
export const FULL_NOW = "No free seat now.";

/** A lower tier with no free seat. It needs one only when the move applies. */
export const FULL_LATER = `${APPLIES_LATER} No free seat now.`;

export type TierOption = { value: string; label: string; description: string };

/**
 * The tiers that this row may move to. An empty list draws no control. With one
 * tier it is empty, because no other tier is left.
 *
 * It is a courtesy, not the rule: the Console refuses an inactive member and a
 * member with no seat. It leaves out the tier that already waits, because a
 * second request for it changes nothing.
 */
export function tierOptions(
  m: MemberRow,
  tiers: readonly SeatTier[],
  change: TierChange | null,
  seats: readonly SeatRow[],
): TierOption[] {
  const present = tierOf(m, tiers);
  if (!present) return [];
  if (m.status === "suspended" || m.status === "removed") return [];
  const full = (slug: string) => seats.find((s) => s.plan_slug === slug)?.available === 0;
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

/** The day with its year, in India as each day of the page, or null. */
function dayOf(iso: string | null | undefined): string | null {
  return iso && !Number.isNaN(Date.parse(iso)) ? formatDay(iso, new Date(), true) : null;
}

/**
 * The line on a row whose change waits. Three states: the date is ahead, the
 * tier is full (`blocked`), or the date has passed and the Console applies the
 * change on its next pass. A locked organization waits in the last state too.
 */
export function waitingLine(
  change: TierChange,
  tiers: readonly SeatTier[],
  nowMs: number,
): string {
  const name = changeName(change, tiers);
  const at = dayOf(change.effective_at);
  if (change.blocked) {
    return `Moves to ${name}${at ? `, due since ${at}` : ""}. Waits for a free seat.`;
  }
  if (!at) return `Moves to ${name} at the end of the paid period.`;
  return Date.parse(change.effective_at) <= nowMs
    ? `Due to move to ${name} since ${at}.`
    : `Moves to ${name} on ${at}.`;
}

// ── The four writes of a row ───────────────────────────────────────────────

/** `tier` is the tier to move to. Each other act names no tier. */
export type SeatAct =
  | { kind: "move"; tier: string }
  | { kind: "cancel" | "release" | "assign" };

/**
 * The route and the body of one act. `slug` is the organization of the page.
 *
 * A release names the plan that the member HOLDS. The first plan of the catalog
 * is Standard, and a release of Standard frees nothing for a member on Pro. It
 * never names an app plan.
 */
export function seatRequest(
  act: SeatAct,
  slug: string,
  m: MemberRow,
  tiers: readonly SeatTier[],
  offered: string,
): { path: string; body: Record<string, string> } {
  switch (act.kind) {
    case "move":
      return {
        path: "/api/operator/seats/tier",
        body: { org_slug: slug, member_email: m.email, seat_tier: act.tier },
      };
    case "cancel":
      return {
        path: "/api/operator/seats/tier/cancel",
        body: { org_slug: slug, member_email: m.email },
      };
    case "release":
      return {
        path: "/api/operator/seats/release",
        body: { org_slug: slug, plan_slug: tiers.length ? releaseSlug(m, tiers) : offered, email: m.email },
      };
    case "assign":
      return {
        path: "/api/operator/seats",
        body: { org_slug: slug, plan_slug: offered, email: m.email },
      };
  }
}

function releaseSlug(m: MemberRow, tiers: readonly SeatTier[]): string {
  return tierOf(m, tiers)?.plan_slug ?? CORE_PLAN;
}

function parse(text: string): Record<string, unknown> {
  try {
    const body: unknown = JSON.parse(text);
    return body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** An answer that does not say whether the write happened, or no answer. */
export function notConfirmed(who: string, status?: number): string {
  const code = status === undefined ? "" : ` (${status})`;
  return (
    `The Console did not confirm the change for ${who}${code}. ` +
    "Check the row, then try again."
  );
}

/**
 * The sentence for a waiting change that this write replaced or dropped. The
 * Console does not name the old change, so `before` is what the page knew. "No
 * longer waits" is true also when somebody else cancelled it.
 */
function dropped(before: TierChange | null, now: string | null, tiers: readonly SeatTier[]): string {
  if (!before || before.to_tier === now) return "";
  return ` The move to ${changeName(before, tiers)} no longer waits.`;
}

/**
 * What one write says to the operator. The answer of the server decides it.
 *
 * A 4xx is a refusal, so nothing changed, and the Console's own words follow.
 * A 5xx, a lost connection and an answer that cannot be read say nothing about
 * the write, so the words never claim that nothing changed.
 */
export function seatWords(
  act: SeatAct,
  m: MemberRow,
  answer: { status?: number; text: string } | null,
  tiers: readonly SeatTier[],
  before: TierChange | null,
): SeatAnswer {
  const who = m.email;
  const status = answer?.status;
  if (!answer || status === undefined) return { ok: false, text: notConfirmed(who) };
  // The seat route has whole sentences that name the person: on a success, and
  // on the Aroh brand for the membership too. A bare refusal goes on below.
  if (act.kind === "assign") {
    const said = seatAnswer(who, status, answer.text);
    if (said.ok && parse(answer.text).assigned !== true) {
      return { ok: false, text: notConfirmed(who, status) };
    }
    if (said.ok || said.text.includes(who)) return said;
  }
  if (status >= 500) return { ok: false, text: notConfirmed(who, status) };
  if (status < 200 || status >= 300) {
    const reason = refusalReason(answer.text, (slug, name) =>
      tiers.some((t) => t.plan_slug === slug) ? tierName(slug, tiers) : name,
    ).replace(/[\s.]+$/, "");
    return {
      ok: false,
      text: `Not done (${status}): ${reason}. This request changed nothing for ${who}.`,
    };
  }
  const said = parse(answer.text);
  if (act.kind === "cancel") return cancelWords(said, who, status);
  if (act.kind === "release") return releaseWords(said, m, status, tiers, before);
  return moveWords(said, who, status, tiers, before);
}

function cancelWords(said: Record<string, unknown>, who: string, status: number): SeatAnswer {
  if (said.cancelled === true) {
    return { ok: true, text: `The change is cancelled. ${who} keeps the present tier.` };
  }
  return said.cancelled === false
    ? { ok: true, text: `No change was waiting for ${who}.` }
    : { ok: false, text: notConfirmed(who, status) };
}

function releaseWords(
  said: Record<string, unknown>,
  m: MemberRow,
  status: number,
  tiers: readonly SeatTier[],
  before: TierChange | null,
): SeatAnswer {
  // With one tier the page names none.
  const seat = tiers.length ? `${tierName(releaseSlug(m, tiers), tiers)} seat` : "seat";
  if (said.released === true) {
    return {
      ok: true,
      text:
        `${m.email} holds no ${seat} now. They stay on the list.` +
        dropped(before, null, tiers),
    };
  }
  // An older Console sends no tiers, so the act released Core. A person on
  // another plan keeps that seat, and "held no seat" would be false.
  if (said.released === false && !tiers.length && m.seats.length > 0 && !m.seats.includes(CORE_PLAN)) {
    const holds = m.seats.map((x) => seatName(x, tiers)).join(", ");
    return { ok: false, text: `Nothing changed. ${m.email} still holds: ${holds}.` };
  }
  return said.released === false
    ? { ok: true, text: `${m.email} held no ${seat} any more.` }
    : { ok: false, text: notConfirmed(m.email, status) };
}

/**
 * The words after "Release seat" of the by-email form. `released: false` means
 * that the person held no seat of that plan, so nothing is free again. `m` is
 * the person on the roster, or null when the roster does not hold them.
 */
export function emailReleaseWords(
  who: string,
  plan: { slug: string; name: string },
  answer: { status?: number; text: string } | null,
  m: MemberRow | null,
  tiers: readonly SeatTier[],
): SeatAnswer {
  const status = answer?.status;
  if (!answer || status === undefined || status >= 500) {
    return { ok: false, text: notConfirmed(who, status) };
  }
  if (status < 200 || status >= 300) return seatAnswer(who, status, answer.text);
  const said = parse(answer.text);
  if (said.released === true) return { ok: true, text: `${who}'s ${plan.name} seat is free again.` };
  if (said.released !== false) return { ok: false, text: notConfirmed(who, status) };
  // The roster can be older than the answer, so it never names this plan again.
  const others = (m?.seats ?? []).filter((s) => s !== plan.slug).map((s) => seatName(s, tiers));
  const holds =
    others.length > 0
      ? ` They hold: ${others.join(", ")}.`
      : m?.seats.length === 0
        ? " They hold no seat."
        : "";
  return { ok: false, text: `${who} held no ${plan.name} seat, so nothing changed.${holds}` };
}

function moveWords(
  said: Record<string, unknown>,
  who: string,
  status: number,
  tiers: readonly SeatTier[],
  before: TierChange | null,
): SeatAnswer {
  // An answer that names no tier says nothing that the page can repeat.
  if (typeof said.seat_tier !== "string" || typeof said.from_tier !== "string") {
    return { ok: false, text: notConfirmed(who, status) };
  }
  const to = tierName(said.seat_tier, tiers);
  const from = tierName(said.from_tier, tiers);
  const at = dayOf(typeof said.effective_at === "string" ? said.effective_at : null);
  const waits = said.blocked === true || at !== null;
  let text = `${who} stays on ${from}.`;
  if (said.changed === true) text = `${who} is now on ${to}.`;
  else if (said.blocked === true) text = `${who} keeps ${from} until a ${to} seat is free.`;
  else if (at) text = `${who} keeps ${from} until ${at}, and then moves to ${to}.`;
  return { ok: true, text: text + dropped(before, waits ? said.seat_tier : null, tiers) };
}
