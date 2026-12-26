import { productName } from "@/lib/brand";
// Pure display helpers for the operator console.
//
// ⚠️ NO money arithmetic happens here beyond formatting. MRR and prices arrive
// as integer PAISE from the Console (the ONE denomination, customer_console.md
// §9.2) and are only formatted, never summed, on this side — the browser
// formats, it never converts. Credit balances arrive as decimal strings and are
// rendered verbatim. This mirrors the customer workbench's rule that the client
// names no price and sums no basket.

export type SeatRow = {
  plan_slug: string;
  purchased: number;
  assigned: number;
  available: number;
  oversubscribed: boolean;
};

export type OrgRow = {
  slug: string;
  name: string;
  status: string;
  subscription_status: string | null;
  provider: string | null;
  trial_ends_at: string | null;
  current_period_end: string | null;
  export_until: string | null;
  credit_balance: string;
  mrr_paise: number;
  /** LIVE `cc_live_` keys this organization holds.
   *
   * 🔴 **Zero means nothing this customer's deployment does can be served.**
   * Their box presents this key to the Router on every AI call.
   *
   * ⚠️ **Optional, and it defaults to 0 at the read** — a Console predating
   * the field sends nothing, and treating that as "no key" would put a red
   * step on a customer who may well have one. `readOrgs` decides. */
  live_keys?: number;
  seats: SeatRow[];
};

export type OrgList = { organizations: OrgRow[] };
/**
 * One member of a customer's organization, from `GET /billing/summary`
 * (D49 · `launch_surface.md` §7 / LS-9).
 *
 * The operator console could already assign and release a seat by typed email;
 * what it could not do was SEE whom to act on. `seats` is the member's live
 * plan slugs — **empty means Unassigned** — from the same pair of store reads
 * the customer's own Organisation surface uses, so an operator and a customer
 * admin looking at one organization cannot be shown different answers.
 */
export type MemberRow = {
  email: string;
  role: string;
  status: string;
  seats: string[];
};

/** Whether this member holds any live seat. The whole of Seated vs Unassigned. */
export function isSeated(m: MemberRow): boolean {
  return Array.isArray(m.seats) && m.seats.length > 0;
}

/** The seat button one roster row offers, or null for none.
 *
 * A removed person takes no new seat. The Console refuses to seat somebody
 * who is not a member, and a button whose only outcome is a refusal is the
 * wrong shape. A removed row that still holds a seat keeps Release, so the
 * operator can free the seat that the removal did not. */
export function seatControl(m: MemberRow): "release" | "assign" | null {
  if (isSeated(m)) return "release";
  return m.status === "removed" ? null : "assign";
}

/**
 * Read the roster off a `/billing/summary` body, tolerating its absence.
 *
 * A Console predating LS-9 sends no `members` key at all, and this console is
 * deployed independently of it — so `[]` here must mean "no roster arrived",
 * which the caller renders as a notice rather than as "this customer has no
 * members". A malformed row is dropped rather than crashing the page: an
 * operator surface that white-screens on one bad row is worse than one showing
 * the other nine.
 */
export function readMembers(body: unknown): MemberRow[] {
  const raw = (body as { members?: unknown } | null)?.members;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((m): m is MemberRow => typeof (m as MemberRow)?.email === "string")
    .map((m) => ({
      email: m.email,
      role: typeof m.role === "string" ? m.role : "",
      status: typeof m.status === "string" ? m.status : "",
      seats: Array.isArray(m.seats) ? m.seats : [],
    }));
}

/**
 * One organization key as the Console reports it (CP-11 slice 1).
 *
 * ⚠️ **There is no `token` field, and there never can be.** `store.list_keys`
 * excludes `key_hash` at the SQL level and the token itself was never stored at
 * all. The mint response is the only moment the secret exists.
 */
export type KeyRow = {
  prefix: string;
  label: string | null;
  created_at: string;
  revoked: boolean;
};

/**
 * Read the key list off a `GET /keys` body, tolerating its absence.
 *
 * Same contract as `readMembers`: `[]` means "no list arrived", the caller says
 * which, and one malformed row is dropped rather than white-screening a surface
 * an operator is using to revoke a leaked credential.
 */
export type LedgerRow = {
  /** The STRING the Console sent — NUMERIC(14,4), never re-formatted. */
  delta: string;
  reason: string;
  ref: string | null;
  created_at: string;
};

/** The ledger entries, tolerant of a Console predating the read. */
export function readLedger(body: unknown): LedgerRow[] {
  const raw = (body as { entries?: unknown } | null)?.entries;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((e): e is LedgerRow => typeof (e as LedgerRow)?.delta === "string")
    .map((e) => ({
      delta: e.delta,
      reason: typeof e.reason === "string" ? e.reason : "",
      ref: typeof e.ref === "string" ? e.ref : null,
      created_at: typeof e.created_at === "string" ? e.created_at : "",
    }));
}

/** Whether a ledger row ADDS credits. `Number()` only to compare — what
 *  renders stays the string the Console sent. */
export function ledgerAdds(row: LedgerRow): boolean {
  return Number(row.delta) > 0;
}

export function readKeys(body: unknown): KeyRow[] {
  const raw = (body as { keys?: unknown } | null)?.keys;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((k): k is KeyRow => typeof (k as KeyRow)?.prefix === "string")
    .map((k) => ({
      prefix: k.prefix,
      label: typeof k.label === "string" ? k.label : null,
      created_at: typeof k.created_at === "string" ? k.created_at : "",
      revoked: k.revoked === true,
    }));
}

/** Live keys first, revoked ones after — a revoked key is history, not a tool. */
export function liveKeys(keys: KeyRow[]): KeyRow[] {
  return keys.filter((k) => !k.revoked);
}

/**
 * How many people hold a seat, and how many do not.
 *
 * ⚠️ **These count PEOPLE, not seats.** One person on two plans is one seated
 * row and two assigned seats; the seat counts are `seatsTotals`' — the
 * Console's own `seat_counts` — and presenting this tally as them would be
 * quietly wrong exactly where it matters.
 *
 * ⚠️ A REMOVED person is not counted. They are on the roster so an operator
 * can delete them, but they are not one of the organization's people, and
 * "3 of 6 seated" with two of the six gone reads as three people waiting
 * for a seat.
 */
export function memberTally(
  members: MemberRow[],
): { total: number; seated: number; unassigned: number } {
  const current = members.filter((m) => m.status !== "removed");
  const seated = current.filter(isSeated).length;
  return { total: current.length, seated, unassigned: current.length - seated };
}


export type CatalogPlan = {
  slug: string;
  name: string;
  kind: string;
  price_paise: number;
  sort_order: number;
};

export type Catalog = { plans: CatalogPlan[] };

const INR = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
});

// Integer paise → a ₹ string. Division by 100 is the only arithmetic, and it is
// exact for the integer paise the Console emits.
export function formatPaise(paise: number): string {
  return INR.format(paise / 100);
}

// A short "core 1/2, sales 0/3" seat digest for the list — assigned/purchased
// per plan, in the order the Console returned them (catalog order).
export function seatsDigest(seats: SeatRow[]): string {
  if (seats.length === 0) return "—";
  return seats
    .map((s) => `${s.plan_slug} ${s.assigned}/${s.purchased}`)
    .join(", ");
}

// A trial-expiry / date field for display: the ISO string's date part, or "—"
// when the column is null (never a coerced sentinel date).
export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return iso.slice(0, 10);
}

/** An ISO instant as "2026-09-20 14:05 UTC", or "—".
 *
 * 🔴 **Deterministic on purpose, and that is the whole point.**
 * `toLocaleString()` reads the RUNTIME's locale and zone. Next renders every
 * page on the server first, so Node formatted "20/9/2026" and the browser
 * formatted "20/09/2026" — a hydration mismatch that makes React throw away
 * the server HTML for that subtree. Measured on /pricing, 2026-09-20.
 *
 * ⚠️ **UTC, and it says so.** The box runs UTC and the logs are UTC, so an
 * operator comparing this to a log line must not be silently shown their own
 * zone. Slicing the ISO string cannot drift, because nothing is parsed.
 */
export function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  const t = iso.trim();
  // Not an ISO instant we can slice? Show it verbatim rather than guess.
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(t)) return t;
  return `${t.slice(0, 10)} ${t.slice(11, 16)} UTC`;
}

// The lifecycle targets the Access control offers — ADVISORY UX only.
// The Console's `assert_transition` graph is the authority and re-checks every
// move (a refused transition is a 409); this list only decides which button to
// draw, so it is deliberately coarse and never the fence.
//
// ⚠️ `trial` and `past_due` MUST offer `active`. Activating a subscription
// deliberately does NOT touch `organization.status` — a customer who pays while
// suspended holds a paid term and stays suspended until an operator posts the
// transition — so the lifecycle move is a separate operator act. Until
// 2026-08-23 this returned only Suspend for those two states, so the console
// could sell a subscription and then had no control that could take the
// organization off trial: `hathilabs` sat at `subscription=active` +
// `organization=trial` with no button able to change it.
//
// The display label lives HERE rather than in the button, so a new target
// cannot arrive with the button silently calling it "Resume access".
//
// CP-2g added the offboarding edges: cancel opens the export window from any
// live state, delete (offered from `cancelled` ONLY — the graph's rule) ends
// it. The PURGE in `deleted` is deliberately NOT an edge here — it destroys
// data rather than moving state, so it is its own act with its own typed
// confirmation (`Actions.tsx`'s DangerPanel).
export function lifecycleActions(status: string): { label: string; target: string }[] {
  if (status === "suspended") {
    return [
      { label: "Resume access", target: "active" },
      { label: "Cancel account (export window)", target: "cancelled" },
    ];
  }
  if (status === "cancelled") {
    return [
      { label: "Reinstate account", target: "active" },
      { label: "Mark deleted (ends export window)", target: "deleted" },
    ];
  }
  if (status === "deleted") return [];
  if (status === "trial" || status === "past_due") {
    return [
      { label: status === "trial" ? "End the trial" : "Mark account active", target: "active" },
      { label: "Suspend access", target: "suspended" },
      { label: "Cancel account (export window)", target: "cancelled" },
    ];
  }
  return [
    { label: "Suspend access", target: "suspended" },
    { label: "Cancel account (export window)", target: "cancelled" },
  ];
}

// A purged organization's tombstone slug (CP-2g): `<slug>-purged-<hex6>`.
// ONE home on this side — `Actions.tsx` imports it to suppress the
// DangerPanel; the Console door's `_TOMBSTONE_RE` (customer_console/main.py)
// is the other-language twin and the real fence (it 409s a tombstone
// server-side). Fenced in `format.test.ts`.
export const TOMBSTONE_RE = /-purged-[0-9a-f]{6}$/;

/** WS-50: what each credit-ledger reason means, in plain words. */
export const LEDGER_REASON_WORDS: Record<string, string> = {
  usage: "Spent on AI",
  hold: "Held for a running AI call",
  release: "Hold returned",
  grant: "Free credits added",
  manual: "Paid credits added (bank transfer)",
  purchase: "Bought in the app",
  adjustment: "Correction",
  discount_redemption: "Promotion code",
};

/** WS-50: a subscription status in plain words. */
export function subscriptionWords(status: string | null): string {
  switch (status) {
    case null:
    case undefined:
      return "No paid plan";
    case "active":
      return "Paid, active";
    case "trialing":
      return "Trial";
    case "past_due":
      return "Payment overdue";
    case "canceled":
    case "cancelled":
      return "Cancelled";
    case "unpaid":
      return "Unpaid";
    default:
      return status.replace(/_/g, " ");
  }
}

/**
 * Split the Console's org list into the CUSTOMER ROSTER and the purge
 * tombstones (CP-2g follow-up, owner question 2026-08-24: "should we rather
 * remove HathiLabs completely?"). A tombstone is a bookkeeping record — kept
 * because deleting the row would cascade the billing ledger away with it —
 * but it is not a customer, so it must not sit in the roster or inflate the
 * headline count. Partitioned on the SLUG shape, not on `status`: an org at
 * `deleted` that has NOT been purged yet must stay visible, because the
 * DangerPanel it needs is on its detail page.
 */
export function partitionRoster<T extends { slug: string }>(
  rows: T[],
): { roster: T[]; purged: T[] } {
  return {
    roster: rows.filter((o) => !TOMBSTONE_RE.test(o.slug)),
    purged: rows.filter((o) => TOMBSTONE_RE.test(o.slug)),
  };
}

// The nudge that closes the gap between the two statuses, or `null`.
//
// `organization.status` (the lifecycle) and `org_subscription.status` (the
// billing truth) move independently and legitimately diverge — that is why both
// are on the wire. The one pairing that is almost always an unfinished job is a
// PAID subscription under a `trial` lifecycle: the operator activated the plan
// and had no way to know a second act existed. Measured 2026-08-23.
export function lifecycleHint(
  orgStatus: string,
  subscriptionStatus: string | null,
): string | null {
  if (orgStatus === "trial" && subscriptionStatus === "active") {
    return (
      "Their paid plan is active, but the account itself is still marked " +
      "trial. Use “End the trial” on the Access & keys tab to finish it."
    );
  }
  return null;
}

// Whether a customer can be sold a subscription right now — a fresh/trial org
// with no active subscription. Advisory: the Console 409s a re-activation of an
// already-active subscription regardless.
export function canActivate(subscriptionStatus: string | null): boolean {
  return subscriptionStatus !== "active";
}

/**
 * The seats that ONE price can explain, or null. A price per seat is the revenue
 * of a month divided by these seats. With seats on two plans that price is false:
 * the free pilot seats of a second tier would lower it (PLN-5b).
 */
export function seatsOnOnePlan(seats: SeatRow[]): number | null {
  const held = seats.filter((s) => s.purchased > 0);
  return held.length === 1 ? held[0].purchased : null;
}

// Overall seats across plans — SEAT counts, never money (the no-summing rule at
// the top of this file is about paise; seats are not a denomination).
export function seatsTotals(
  seats: SeatRow[],
): { assigned: number; purchased: number; oversubscribed: boolean } | null {
  if (seats.length === 0) return null;
  let assigned = 0;
  let purchased = 0;
  let oversubscribed = false;
  for (const s of seats) {
    assigned += s.assigned;
    purchased += s.purchased;
    oversubscribed = oversubscribed || s.oversubscribed;
  }
  return { assigned, purchased, oversubscribed };
}

// Whole days from `now` until the ISO timestamp (negative = past). Takes `now`
// as a parameter so the maths is testable; callers default it. Null/garbage in,
// null out — never a coerced sentinel date.
export function daysUntil(iso: string | null, now: Date): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  // `|| 0` normalises Math.ceil's -0 (a few hours into the past) to +0, so
  // "today" compares equal under Object.is in callers and tests alike.
  return Math.ceil((t - now.getTime()) / 86_400_000) || 0;
}

// A human trial-expiry hint: "ends in 12 days" / "ends today" / "ended 3 days
// ago". Display copy only — the Console decides what an expired trial means.
export function trialHint(iso: string | null, now: Date): string | null {
  const d = daysUntil(iso, now);
  if (d === null) return null;
  if (d > 1) return `ends in ${d} days`;
  if (d === 1) return "ends tomorrow";
  if (d === 0) return "ends today";
  if (d === -1) return "ended yesterday";
  return `ended ${-d} days ago`;
}

// Plain-language meaning of an org lifecycle status, shown beside the pill so
// the operator never has to guess. Unknown statuses get a neutral line rather
// than an invented meaning.
export function statusHelp(status: string): string {
  switch (status) {
    case "active":
      return "Fully operational — members can sign in and use the app.";
    case "trial":
      return `Trying ${productName()} for free. Activate a paid plan once they subscribe.`;
    case "suspended":
      // ⚠️ Matches lifecycle.py's truth table: suspended keeps LOGIN working
      // (so they can pay) while locking features. "Blocks sign-in" was the
      // exact misread the backend's own module note warns about.
      return (
        "Sign-in still works so they can pay. AI and seat changes are " +
        "locked until you resume them."
      );
    case "past_due":
      return "Payment is overdue — access continues while you follow up.";
    case "cancelled":
      return (
        "Cancelled — the export window is open: sign-in works, features are " +
        "locked, data is retained. Reinstate or, when the window ends, mark " +
        "deleted."
      );
    case "deleted":
      return (
        "Deleted — sign-in refused, export window over. Data still exists " +
        "until you run the purge below."
      );
    default:
      return "";
  }
}

// ⚠️ `suggestSlug` MOVED to `lib/slug.ts` on 2026-09-15, and it must not come
// back here. The copy that lived at this spot cut at 40 characters where the
// canonical vocabulary cuts at 63, and it never re-trimmed a trailing hyphen
// after the cut — so it could suggest a value that is not a DNS label, into the
// cross-plane join key, through a Console door that checked nothing.
// `lib/slug.ts` is the fenced copy of the one vocabulary; import from there.
// Fence: `tests/unit/test_subdomain_host_vocabulary.py`.

// Why the Plan pickers can be empty, in the operator's language — or `null`
// when the ladder arrived fine.
//
// ⚠️ This exists because the page used to fold ANY non-200 catalog read into
// `plans: []`. That rendered an empty dropdown over a permanently disabled
// Activate button and said nothing, so the operator could not tell "this
// customer cannot be activated" from "this console cannot reach the price
// list" — measured 2026-08-23 against `hathilabs`, where the real cause was
// the Console's catalog door refusing the operator token.
//
// The two ways the picker ends up empty are DIFFERENT problems with different
// fixes, so they get different sentences: a failed read is a wiring fault, an
// empty-but-successful read is a catalog with no active row.
export function plansNotice(
  status: number,
  planCount: number,
): string | null {
  if (status === 401 || status === 403) {
    return (
      `The Customer Console refused this console's operator token for the ` +
      `price list (${status}). Nothing can be activated until it accepts it.`
    );
  }
  if (status === 503) {
    return "The Customer Console is not configured to serve the price list (503).";
  }
  if (status !== 200) {
    return `The Customer Console returned ${status} for the price list.`;
  }
  if (planCount === 0) {
    return (
      "The Customer Console returned an empty price list — no plan is active " +
      "in the catalog, so there is nothing to activate on."
    );
  }
  return null;
}

// ── Credit lots (migration 028, `credit_pricing.md` §6) ────────────────────
//
// 🔴 **What a balance CANNOT say.** `credit_balance` is one number. It cannot
// say what those credits cost, when they lapse, or whether anybody paid for
// them — so a refund cannot be computed and deferred revenue cannot be
// reported. The lot answers all three.

export type CreditLot = {
  id: number;
  /** `purchase` | `trial` | `promo` | `refund` | `grant`. */
  source: string;
  /** Money and credits as the STRINGS the Console sent. */
  credits: string;
  creditsUsed: string;
  remaining: string;
  /** ⚠️ **NULL means nobody paid. `"0"` means somebody paid nothing on
   *  purpose** — a fully discounted pack. A refund must tell them apart, so
   *  the board must draw them apart. */
  pricePaidInr: string | null;
  /** NULL means these credits do not expire, which is the shipped policy
   *  until D74 is taken. */
  expiresAt: string | null;
};

/** The lots on a billing summary, in the order they will BURN.
 *
 * ⚠️ **`undefined` when the Console sent no `credit_lots` key at all**, which
 * is a Console predating migration 028. That is NOT the same as "this customer
 * has no lots", and the board says which it is rather than drawing an empty
 * table over a missing feature. */
export function readCreditLots(body: unknown): CreditLot[] | undefined {
  const raw = (body as { credit_lots?: unknown })?.credit_lots;
  if (!Array.isArray(raw)) return undefined;
  return raw.map((r) => {
    const row = r as Record<string, unknown>;
    return {
      id: Number(row.id),
      source: String(row.source ?? ""),
      credits: String(row.credits ?? "0"),
      creditsUsed: String(row.credits_used ?? "0"),
      remaining: String(row.remaining ?? "0"),
      // ⚠️ `?? null`, never `String(...)`. A null price must stay null —
      // `String(null)` is "null", which would draw as a price.
      pricePaidInr:
        row.price_paid_inr === null || row.price_paid_inr === undefined
          ? null
          : String(row.price_paid_inr),
      expiresAt:
        row.expires_at === null || row.expires_at === undefined
          ? null
          : String(row.expires_at),
    };
  });
}

/** Plain words for a lot's source. An operator should not read a slug. */
export const LOT_SOURCE_LABEL: Record<string, string> = {
  purchase: "Bought (paid)",
  trial: "Free trial",
  promo: "Promotion (free)",
  refund: "Refund (free)",
  grant: "Free grant",
};

// ── Money, rendered ──────────────────────────────────────────────────────
//
// 🔴 **The Console sends money as STRINGS, on purpose, and this console was
// printing them verbatim.** `NUMERIC(14,4)` and `NUMERIC(14,6)` arrive as
// `4022.8130`, `2500.0000`, `$8.25746700` and `4000.000000`, and every one of
// those reached an operator exactly like that. Measured 2026-09-20.
//
// ⚠️ **It was a LAYOUT defect as well as a reading one.** `4000.000000 in /
// 12000.000000 out per 1M` is a 260px `white-space: nowrap` chip, so the
// tiers page scrolled sideways at phone width — 463px of document in a 390px
// window. Shortening the number fixed the overflow that no amount of CSS on
// the chip would have.
//
// ⚠️ **Parse, never re-serialise through a float, for anything we ADD.**
// These functions are for DISPLAY only. Summing them is how a total stops
// agreeing with its rows, which is the reason the Console sends strings in
// the first place.

const GROUPED = new Intl.NumberFormat("en-IN", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

/** For a figure too small to survive two decimals. See `formatCredits`. */
const FINE = new Intl.NumberFormat("en-IN", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 6,
});

/** A credit figure an operator can read: grouped, at most 2 decimals, and
 *  trailing zeros dropped. `4022.8130` → `4,022.81`, `2500.0000` → `2,500`.
 *
 *  ⚠️ An unparseable value comes back UNCHANGED rather than as `NaN` or `—`.
 *  If the Console ever sends a shape we did not expect, the operator should
 *  see it and say so — not watch it become a dash that reads as "none". */
export function formatCredits(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  // 🔴 A balance that is SMALL is not a balance that is ZERO. Rounding
  // `0.0040` to `0` tells an operator the customer has nothing left, which is
  // the one direction a credit figure must never be wrong in — they would top
  // up an account that did not need it, or refuse one that did.
  if (n !== 0 && Math.abs(n) < 0.01) return FINE.format(n);
  return GROUPED.format(n);
}

/** Provider cost in dollars. Two decimals down to a cent, then four — a
 *  per-call vendor charge is legitimately a fraction of a cent, and rounding
 *  it to `$0.00` would report our cost as nothing. */
export function formatUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  if (n === 0) return "$0";
  const dp = Math.abs(n) >= 0.01 ? 2 : 4;
  const s = n.toLocaleString("en-IN", {
    minimumFractionDigits: dp,
    maximumFractionDigits: dp,
  });
  return n < 0 ? `-$${s.slice(1)}` : `$${s}`;
}

/** A rate-card number, which carries six decimals in the database and needs
 *  none of them on screen. `4000.000000` → `4,000`, `0.280000` → `0.28`. */
export function formatRate(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return GROUPED.format(n);
}
