// "Seat a person by email" — pure rules and readers only (task 6348).
//
// Ishaan seated a person on an Aroh company on 2026-12-15. The Plan list
// offered "Metorite", the press wrote a Console seat and no membership, and
// the person still saw the no-company screen of the app. Three rules fix it,
// and they live here so that `seatAssign.test.ts` covers them with no
// renderer (DESIGN.md §7 rule 5):
//
//   * `seatPlans` — the Plan list holds the plans that the org holds seats
//     on, not the whole catalog.
//   * `planLabel` — the Core plan is the product. Migration 008 named it
//     "Metorite", so on another brand it takes that brand's product name.
//   * `seatAnswer` — every answer of `/api/operator/seats` becomes one
//     sentence that an operator can act on. No silent failure.

import type { CatalogPlan, SeatRow } from "./format";

/** The Core plan. Membership IS the Core seat (D19.3). */
export const CORE_PLAN = "core";

/**
 * The plans an operator can seat a person on, in catalog order.
 *
 * The plans the org holds seats on (`purchased > 0`), when the catalog
 * lists them. With no such plan (a new org, or a read that failed), the
 * whole catalog, so that the control is never empty for no reason.
 */
export function seatPlans(plans: CatalogPlan[], seats: SeatRow[]): CatalogPlan[] {
  const held = new Set(seats.filter((s) => s.purchased > 0).map((s) => s.plan_slug));
  const mine = plans.filter((p) => held.has(p.slug));
  return mine.length > 0 ? mine : plans;
}

/** The name of a plan as this console shows it. */
export function planLabel(plan: CatalogPlan, productName: string): string {
  return plan.slug === CORE_PLAN ? productName : plan.name;
}

/** The plan that the form sends first: the first one offered. */
export function firstPlan(plans: CatalogPlan[]): string {
  return plans[0]?.slug ?? CORE_PLAN;
}

/** One line for the operator. `ok` picks the tone of the result line. */
export type SeatAnswer = { ok: boolean; text: string };

function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function field(body: unknown, key: string): unknown {
  return body && typeof body === "object" ? (body as Record<string, unknown>)[key] : undefined;
}

/**
 * The words of a refusal body: `error`, then `detail`, then the raw text.
 * `nameOf` gives the name of a full plan in the words of the caller.
 */
function reasonOf(body: unknown, nameOf?: (slug: string, name: string) => string): string {
  const error = field(body, "error");
  if (typeof error === "string" && error) return error;
  const detail = field(body, "detail");
  if (typeof detail === "string" && detail) return detail;
  if (detail && typeof detail === "object") {
    const message = field(detail, "message");
    if (typeof message === "string" && message) return message;
    const reason = field(detail, "reason");
    if (reason === "seat_cap_exceeded") {
      const more = field(detail, "buy_more");
      const purchased = field(more, "purchased");
      const assigned = field(more, "assigned");
      const slug = field(more, "plan_slug");
      const sent = field(more, "plan_name");
      const name =
        nameOf && typeof slug === "string" ? nameOf(slug, typeof sent === "string" ? sent : slug) : sent;
      const every = typeof name === "string" && name ? `every ${name} seat` : "every seat";
      return typeof purchased === "number" && typeof assigned === "number"
        ? `${every} is in use (${assigned} of ${purchased}). Raise the seat count first.`
        : `${every} is in use. Raise the seat count first.`;
    }
    if (reason === "holds_another_tier") return "this person already holds a seat of another tier";
    if (typeof reason === "string" && reason) return reason;
  }
  if (typeof body === "string" && body.trim()) return body.trim();
  return "no reason was given";
}

/** The reason in the raw text of a refusal. `seatTiers.ts` puts it in a sentence. */
export function refusalReason(
  text: string,
  nameOf?: (slug: string, name: string) => string,
): string {
  return reasonOf(parse(text), nameOf);
}

/**
 * Read one answer of `POST /api/operator/seats` as one sentence.
 *
 * A 200 says what changed: the seat, and the membership when the route made
 * one. Anything else says who refused and why, and the route's own words
 * already say what was changed and what was not.
 */
export function seatAnswer(email: string, status: number, text: string): SeatAnswer {
  const body = parse(text);
  if (status >= 200 && status < 300) {
    const member = field(body, "member");
    const seat = field(body, "seat") === "already_held" ? "already held a seat" : "now holds a seat";
    if (member && typeof member === "object") {
      const already = field(member, "already_member") === true;
      const registryError = field(field(body, "registry"), "error");
      const roster =
        typeof registryError === "string" && registryError
          ? ` The Console roster was not updated (${registryError}). Press Assign seat again to retry it.`
          : "";
      return {
        ok: true,
        text:
          (already
            ? `${email} ${seat} and was already a member. They can sign in.`
            : `${email} ${seat} and is now a member. They can sign in, or press ` +
              `"check again" in the app.`) + roster,
      };
    }
    return { ok: true, text: `${email} ${seat}.` };
  }
  return { ok: false, text: `Not done (${status}): ${reasonOf(body)}` };
}

/**
 * Does "Assign seat" also make the person a member? On the Aroh brand, for
 * the Core plan, yes (task 6348).
 *
 * The Core seat IS membership (D19.3), and an Aroh box has sign-in resolve
 * off. So a Core seat with no membership lets nobody in. On Metorite the act
 * stays a seat only: a member there joins by an invite of the company's own
 * admin (`Actions.tsx`, `MembersPanel`).
 */
export function seatAddsMember(brandKey: string, planSlug: string): boolean {
  return brandKey === "aroh" && planSlug === CORE_PLAN;
}
