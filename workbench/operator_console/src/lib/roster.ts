// The customer roster — what an operator needs to SEE, not just what the
// Console returns.
//
// 🔴 **The list was sorted by nothing and filtered by nothing.** That is fine
// at two customers and useless at fifty, which is the number this product is
// being built for. Worse, the four headline stats counted lifecycle states and
// none of them answered the question an operator actually opens this page
// with: *is anything wrong, and with whom.*
//
// ⚠️ **Attention is not a status.** A customer can be `active`, paying, and
// still need somebody today — their trial converts tomorrow, or they have
// assigned more seats than they bought. The Console has no column for that
// because it is a JOIN of facts, so it is computed here.
//
// Logic lives in this file rather than the component for the same reason
// `readiness.ts` does: this app's suite carries no React renderer, so anything
// expressed in JSX is untested by construction.

import { daysUntil, formatDay, seatsTotals, TOMBSTONE_RE, trialHint, type OrgRow } from "./format";
import { seatMoneyInr, type CustomerMoney } from "./money";
import type { Tone } from "./tone";

/** How soon a trial counts as "about to convert or lapse". Seven days is one
 *  working week — long enough that an operator can act before the customer
 *  notices, short enough that the flag does not become wallpaper. */
export const TRIAL_SOON_DAYS = 7;

export type Attention = {
  kind: "trial-ending" | "trial-expired" | "oversubscribed" | "past-due" | "owing" | "credits" | "request" | "full" | "subscription";
  label: string;
  tone: Tone;
};

const cap = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);

/** A subscription state that a person must look at, beside `past_due`. */
const SUBSCRIPTION: Record<string, string> = {
  unpaid: "Unpaid",
  canceled: "Plan cancelled",
  cancelled: "Plan cancelled",
  incomplete: "Payment not finished",
};

/** Everything about this customer that wants a human today.
 *
 * ⚠️ Ordered most-urgent first, because the caller renders them in order and a
 * row showing three chips must lead with the one that costs money. */
export function attentionFlags(org: OrgRow, now: Date): Attention[] {
  const out: Attention[] = [];

  if ((org.subscription_status ?? "").trim().toLowerCase() === "past_due") {
    out.push({ kind: "past-due", label: "Payment failed", tone: "danger" });
  } else if (org.status !== "cancelled" && org.status !== "deleted") {
    const label = SUBSCRIPTION[(org.subscription_status ?? "").trim().toLowerCase()];
    if (label) out.push({ kind: "subscription", label, tone: "warn" });
  }

  // 🔴 We pay the vendor for each call of a customer below zero. The balance is
  // on the roster row, so this holds for a customer outside the usage read too.
  if (Number(org.credit_balance) < 0 && !isDeleted(org)) {
    out.push({ kind: "owing", label: "Credits below zero", tone: "danger" });
  } else if (org.credit_notice === "out" && !isDeleted(org)) {
    // Also a new company that got no free credits: its AI does not work.
    out.push({ kind: "credits", label: "No credits", tone: "danger" });
  } else if (org.credit_notice === "low" && !isDeleted(org)) {
    out.push({ kind: "credits", label: "Low credits", tone: "warn" });
  }

  if (org.credit_request && !isDeleted(org)) {
    out.push({ kind: "request", label: "Asked for credits", tone: "warn" });
  }

  if (org.status === "trial") {
    const days = daysUntil(org.trial_ends_at, now);
    if (days !== null && days < 0) {
      out.push({ kind: "trial-expired", label: "Trial ended", tone: "danger" });
    } else if (days !== null && days <= TRIAL_SOON_DAYS) {
      out.push({
        kind: "trial-ending",
        label: cap(trialHint(org.trial_ends_at, now) ?? ""),
        tone: "warn",
      });
    }
  }

  // ⚠️ Oversubscription is a BILLING fact, not a technical one — the seats are
  // already in use and we are not charging for them.
  //
  // ⚠️ **The flag is the SERVER's, and the arithmetic is not a substitute for
  // it.** `seatsTotals` ORs `oversubscribed` across plans while SUMMING the
  // counts, so an org over on one plan and under on another is genuinely
  // oversubscribed with a difference of zero or less. Deriving the label from
  // subtraction alone printed "0 unpaid seats" and, on the under-heavy case, a
  // negative. Trust the flag, and only quantify when the sum agrees.
  const totals = seatsTotals(org.seats);
  if (totals?.oversubscribed) {
    const over = totals.assigned - totals.purchased;
    out.push({
      kind: "oversubscribed",
      label: over > 0 ? `${over} unpaid seats` : "Seats over",
      tone: "warn",
    });
  } else if (org.status === "trial" && totals && totals.purchased > 0 && totals.assigned >= totals.purchased) {
    // A full TRIAL is the moment to sell a plan. A full paid customer is not:
    // it bought the seats that it uses, and a flag on it would be wallpaper.
    out.push({ kind: "full", label: "No free seat", tone: "warn" });
  }

  return out;
}

/** Free-text match over the two things an operator actually types.
 *
 * ⚠️ Name AND slug. The slug is what appears in a URL, a support ticket and a
 * log line, so an operator pasting one must find the customer — searching only
 * the display name would fail on exactly the input they are most likely to
 * have in their clipboard. */
export function matchesQuery(org: OrgRow, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    org.name.toLowerCase().includes(q) || org.slug.toLowerCase().includes(q)
  );
}

export type RosterFilter = "all" | "attention" | "active" | "trial" | "suspended" | "deleted";

export function filterRoster(
  rows: OrgRow[],
  query: string,
  filter: RosterFilter,
  now: Date,
): OrgRow[] {
  return rows.filter((o) => {
    if (!matchesQuery(o, query)) return false;
    // Deleted customers are in no other list and in no other count.
    if (isDeleted(o)) return filter === "deleted";
    if (filter === "all") return true;
    if (filter === "attention") return attentionFlags(o, now).length > 0;
    return o.status === filter;
  });
}

/** A deleted customer: the purge can still be open, or done (a tombstone). */
export function isDeleted(o: { slug: string; status: string }): boolean {
  return o.status === "deleted" || TOMBSTONE_RE.test(o.slug);
}

/** How loud a customer is: money lost now, then how many things want a person. */
const urgency = (o: OrgRow, now: Date): number => {
  const flags = attentionFlags(o, now);
  return flags.length + (flags.some((f) => f.tone === "danger") ? 10 : 0);
};

/** Attention first (the worst leads), then by revenue, then by name.
 *
 * 🔴 The default order was insertion order, which is arrival order, which is
 * meaningless. An operator opening this page should see the customer who needs
 * them at the top without sorting anything. */
export function sortRoster(rows: OrgRow[], now: Date): OrgRow[] {
  return [...rows].sort((a, b) => {
    const aFlags = urgency(a, now);
    const bFlags = urgency(b, now);
    if (aFlags !== bFlags) return bFlags - aFlags;
    const paid = (seatMoneyInr(b) ?? 0) - (seatMoneyInr(a) ?? 0);
    if (paid !== 0) return paid;
    return a.name.localeCompare(b.name);
  });
}

export type SortKey =
  | "name" | "status" | "alert" | "seats" | "credits" | "charged" | "profit" | "renews";
export type Sort = { key: SortKey; dir: "asc" | "desc" };

/** The day that matters next: the trial end, the end of the export, or the
 *  renewal. `null` when the Console holds none. */
export function nextDate(org: OrgRow): { label: "Ends" | "Export ends" | "Renews"; iso: string | null } {
  if (org.status === "trial") return { label: "Ends", iso: org.trial_ends_at };
  if (org.status === "cancelled") return { label: "Export ends", iso: org.export_until };
  if (org.status === "deleted") return { label: "Renews", iso: null };
  return { label: "Renews", iso: org.current_period_end };
}

function sortValue(o: OrgRow, m: CustomerMoney | null, key: SortKey, now: Date): number | string | null {
  switch (key) {
    case "name":
      return o.name.toLowerCase();
    case "status":
      return o.status;
    case "alert":
      return attentionFlags(o, now)[0]?.label ?? null;
    case "seats":
      return seatsTotals(o.seats)?.assigned ?? null;
    case "credits":
      return numberOf(o.credit_balance);
    case "charged":
      return m?.charged.value ?? null;
    case "profit":
      return m?.profit.value ?? null;
    case "renews":
      return numberOf(Date.parse(nextDate(o).iso ?? ""));
  }
}
const numberOf = (v: unknown): number | null => (v !== "" && Number.isFinite(Number(v)) ? Number(v) : null);

/** Sort by one column. A value that is not known goes last in BOTH directions,
 *  so an unknown profit never reads as the smallest one. */
export function sortBy(
  rows: OrgRow[],
  money: Record<string, CustomerMoney | null>,
  sort: Sort,
  now: Date,
): OrgRow[] {
  const sign = sort.dir === "asc" ? 1 : -1;
  const keyed = rows.map((o) => ({ o, v: sortValue(o, money[o.slug] ?? null, sort.key, now) }));
  keyed.sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === b.v ? 0 : a.v === null ? 1 : -1;
    const d = typeof a.v === "string" ? a.v.localeCompare(String(b.v)) : a.v - Number(b.v);
    return d * sign;
  });
  return keyed.map((k) => k.o);
}

/** The next sort after a press: this column, then the other way, then the
 *  first order again. A number starts with the largest. */
export function nextSort(now: Sort | null, key: SortKey): Sort | null {
  const first = ["name", "status", "alert", "renews"].includes(key) ? "asc" : "desc";
  if (now?.key !== key) return { key, dir: first };
  return now.dir === first ? { key, dir: first === "asc" ? "desc" : "asc" } : null;
}

/**
 * The one line under the list: which money is an estimate, and which is not
 * known. A draw before the Console recorded its lots is why most are.
 */
export function moneyNote(
  shown: (CustomerMoney | null)[],
  drawsSince: string | null,
  windowDays: number,
  now: Date,
): string | null {
  const parts: string[] = [];
  if (shown.some((m) => m?.profit.estimated)) {
    const since = drawsSince ? Date.parse(drawsSince) : NaN;
    parts.push(
      since > now.getTime() - windowDays * 86_400_000
        ? `Profit before ${formatDay(drawsSince, now)} is an estimate`
        : "Some profit is an estimate",
    );
  }
  const missing = shown.filter((m) => m === null).length;
  if (missing > 0) parts.push(`Money not known for ${missing}`);
  else if (shown.some((m) => m?.profit.value === null)) parts.push("No credit price is saved");
  return parts.length ? parts.join(". ") : null;
}
