// What each vendor cost US: the other half of the Money page.
//
// 🔴 **Two totals, and one blended number would be a lie.** `costUsd` includes
// the calls that we costed ourselves, from the prices that we saved. Those can
// be old. `measuredUsd` holds only the calls where the vendor STATED the
// charge, so it is the figure that an invoice agrees with.
//
// 🔴 **A zero cost is "not known", never "free".** The read turns an empty sum
// into 0, so "it cost nothing" and "we could not cost it" arrive the same.
//
// The figures stay in dollars, because the invoice is in dollars.

import type { ProviderSpend } from "./contract";

export type VendorRow = {
  provider: string;
  calls: number;
  /** Dollars. `null`: no cost is recorded. */
  cost: number | null;
  /** The part that the vendor stated. `null`: it states no cost at all. */
  stated: number | null;
  /** The part that we worked out. `null` when there is no cost. */
  ours: number | null;
};

const num = (v: string): number => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};
// A sum of floats leaves a residue such as 1e-17. The page shows 4 places.
const round = (n: number): number => Math.round(n * 1e6) / 1e6;

/** The biggest bill first. A vendor with no known cost goes last, or 19 rows
 *  of nothing push the bill off the screen. */
export function vendorRows(spend: ProviderSpend[]): VendorRow[] {
  return spend
    .map((r) => {
      const cost = num(r.costUsd);
      const stated = num(r.measuredUsd);
      return {
        provider: r.provider,
        calls: r.calls,
        cost: cost > 0 ? cost : null,
        stated: stated > 0 ? stated : null,
        ours: cost > 0 ? Math.max(0, round(cost - stated)) : null,
      };
    })
    .sort((a, b) => (b.cost ?? -1) - (a.cost ?? -1) || a.provider.localeCompare(b.provider));
}

export type VendorTotal = { cost: number; stated: number; ours: number; unknown: number };

/** `null` when no vendor has a known cost: there is no bill to total. */
export function vendorTotal(rows: VendorRow[]): VendorTotal | null {
  const cost = round(rows.reduce((t, r) => t + (r.cost ?? 0), 0));
  if (cost <= 0) return null;
  const stated = round(rows.reduce((t, r) => t + (r.stated ?? 0), 0));
  return { cost, stated, ours: Math.max(0, round(cost - stated)), unknown: rows.filter((r) => r.cost === null).length };
}

/** Cents, so a column lines up. ⚠️ Under one dollar it shows four places: two
 *  places would show a vendor of many cheap calls as free. */
export function formatUsd(n: number): string {
  const places = n > 0 && n < 1 ? 4 : 2;
  return `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: places })}`;
}
