// The rules of the forms on the customer page: the body that each one sends,
// and why its button is still off. `customerForms.test.ts` is the fence.
//
// The Console decides. These rules only stop a request that it would refuse,
// or that nobody could check later.

import type { SeatRow } from "./format";

/** Over this many credits the Console asks for an admin (`check_credit_amount`). */
export const ADMIN_CREDITS = 15_000;

export type CreditKind = "grant" | "manual" | "adjustment";
export type CreditForm = { credits: string; /** "" until a person chooses. A first choice of Free gave paid credits away. */ kind: CreditKind | ""; ref: string; paid: string };

/** The kinds, in words. Free credits earn nothing, and only paid ones count as
 *  charged. A correction is another entry. It never edits one. */
export const CREDIT_KINDS: { key: CreditKind; label: string; hint: string }[] = [
  { key: "grant", label: "Free", hint: "Earns nothing" },
  { key: "manual", label: "Paid by bank", hint: "Counts as charged" },
  { key: "adjustment", label: "Correction", hint: "A new entry, such as -50" },
];

export function creditsBlocked(f: CreditForm): string | null {
  const n = Number(f.credits);
  if (!f.credits.trim()) return "Type the credits";
  if (!Number.isFinite(n) || n === 0) return "Type a number";
  if (!f.kind) return "Choose the kind";
  if (f.kind !== "manual") return null;
  // 🔴 The reference is the dedupe key: the Console refuses the same one twice.
  // A payment with none cannot be checked later.
  if (!f.ref.trim()) return "Type the bank reference";
  if (f.paid.trim() && (!/^\d+(\.\d{1,2})?$/.test(f.paid.trim()) || n <= 0)) return "Check the amount";
  return null;
}

export function creditsBody(slug: string, f: CreditForm): Record<string, unknown> {
  return {
    org_slug: slug,
    credits: f.credits.trim(),
    reason: f.kind,
    ...(f.ref.trim() ? { ref: f.ref.trim() } : {}),
    // What they paid goes on the credits, so Money shows what these earned.
    ...(f.kind === "manual" && f.paid.trim() ? { price_paid_inr: f.paid.trim() } : {}),
  };
}

export type CountForm = { plan: string; count: string; reason: string };

export function countBlocked(f: CountForm, seats: readonly SeatRow[]): string | null {
  const n = Number(f.count);
  if (!f.plan) return "Choose a plan";
  if (!f.count.trim() || !Number.isInteger(n) || n < 0) return "Type a whole number";
  const used = seats.find((s) => s.plan_slug === f.plan)?.assigned ?? 0;
  if (n < used) return `${used} in use. Release a seat first`;
  if (f.reason.trim().length < 3) return "Say why";
  return null;
}

export const countBody = (slug: string, f: CountForm): Record<string, unknown> => ({
  org_slug: slug,
  plan_slug: f.plan,
  seats: Number(f.count),
  reason: f.reason.trim(),
});

export type PlanForm = { plan: string; seats: string; credits: string; reference: string };

export function planBlocked(f: PlanForm): string | null {
  const n = Number(f.seats);
  if (!f.plan) return "Choose a plan";
  if (!f.seats.trim() || !Number.isInteger(n) || n < 1) return "Type the seats";
  return null;
}

export const planBody = (slug: string, f: PlanForm): Record<string, unknown> => ({
  org_slug: slug,
  plan_slug: f.plan,
  seats: Number(f.seats),
  ...(f.credits.trim() ? { credits: f.credits.trim() } : {}),
  ...(f.reference.trim() ? { reference: f.reference.trim() } : {}),
});

/**
 * A paid plan that started, on an account that is still on trial. The first
 * write needs an editor and the second an admin, so an editor can stop half
 * way. The words name who can finish it.
 */
export const halfStarted = (why: string): string =>
  `The plan started. The account is still on trial, and an admin must end it. ${why}`;

/** The new key of a mint answer. Null: the key EXISTS, and nobody can read it. */
export function keyFrom(body: unknown): { prefix: string; token: string } | null {
  const b = (body ?? {}) as { prefix?: unknown; token?: unknown };
  return typeof b.prefix === "string" && b.prefix && typeof b.token === "string" && b.token
    ? { prefix: b.prefix, token: b.token }
    : null;
}

/** ⚠️ Not a plain failure. That would invite a second mint, and leave a live
 *  key that nobody knows about. */
export const KEY_UNREADABLE = "The key exists, but its text did not arrive. Revoke the newest key.";

/** Did the purge find no such company in the app? Then a person must say if an
 *  older purge took it, or if this console looks at the wrong server. */
export function asksAbsent(text: string): boolean {
  try {
    return (JSON.parse(text) as { needs_accept_absent?: unknown } | null)?.needs_accept_absent === true;
  } catch {
    return false;
  }
}
export const ABSENT = "The app has no such company. Is the server right?";
/** 🔴 What a finish on the wrong server costs. */
export const ERASES = "This erases our only record of where their data is.";

/** The receipt of a purge, for a person to keep. */
export function receiptText(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}
