// The reads of one customer page. SERVER ONLY.
//
// 🔴 Each read fails alone. The numbers of the customer come from `/orgs`, so a
// failed price list, roster or key list says so in its own place and never
// blanks the page. "None" and "it would not tell me" must never look alike: the
// reader can be here to revoke a key that leaked.

import {
  billingSummary,
  catalog,
  ConsoleUnconfigured,
  creditLedger,
  listKeys,
  listOrganizations,
  orgUsage,
  readActivity,
  usageBreakdown,
  usageDaily,
} from "@/lib/console";
import { staffActs, type StaffAct } from "@/lib/customerActs";
import {
  plansNotice,
  readCreditLots,
  readKeys,
  readLedger,
  readMembers,
  type Catalog,
  type CatalogPlan,
  type CreditLot,
  type KeyRow,
  type LedgerRow,
  type MemberRow,
  type OrgList,
  type OrgRow,
} from "@/lib/format";
import { priceFrom, type Price } from "@/lib/money";
import { consoleQuery, type UsageRange } from "@/lib/range";
import { readSeatPicture, type SeatPicture } from "@/lib/seatTiers";
import { readBreakdown, type OrgUsageRow, type OrgUsageView, type UsageBreakdown, type UsageDay } from "@/lib/usage";

/** A read that gave a value, or the sentence that says why it did not. */
export type Got<T> = { value: T; error: null } | { value: null; error: string };

export type Customer = {
  org: OrgRow;
  plans: CatalogPlan[];
  /** Why there is no plan to choose, or null. */
  plansError: string | null;
  members: Got<MemberRow[]>;
  /** The seats, the roster and the tiers of the same read, or null. */
  picture: SeatPicture | null;
  /** ⚠️ A Console from before the lots gives an error here, and never "none". */
  lots: Got<CreditLot[]>;
  keys: Got<KeyRow[]>;
  ledger: Got<LedgerRow[]>;
  usage: Got<{
    /** ⚠️ Null can mean "no traffic" or "below the cut of the list" (H-76).
     *  `customerUsageState` tells the two apart. */
    row: OrgUsageRow | null;
    price: Price | null;
    /** False: a Console from before the field. That is not "no price saved". */
    priceReported: boolean;
    drawsSince: string | null;
  }>;
  days: UsageDay[];
  breakdown: Got<UsageBreakdown>;
  acts: Got<StaffAct[]>;
};

type Res = { status: number; body: string };

const answered = (status: number) => `The Console answered ${status}.`;

function got<T>(res: Res, read: (body: unknown) => T | null, missing = "This Console does not report it."): Got<T> {
  if (res.status !== 200) return { value: null, error: answered(res.status) };
  try {
    const value = read(JSON.parse(res.body));
    return value === null ? { value: null, error: missing } : { value, error: null };
  } catch {
    return { value: null, error: "The answer was not readable." };
  }
}

export async function loadCustomer(
  slug: string,
  authToken: string | undefined,
  range: UsageRange,
  now: Date,
): Promise<{ customer: Customer | null; error: string | null }> {
  // ⚠️ Every read carries the CALLER's session. One without it reaches the
  // Console as `breakglass`: past the role matrix, and logged on each view.
  const d = { authToken };
  const q = consoleQuery(range);
  let res: Res[];
  try {
    res = await Promise.all([
      listOrganizations(d),
      catalog(d),
      billingSummary(slug, d),
      listKeys(slug, d),
      creditLedger(slug, d),
      orgUsage(30, d, q),
      usageDaily(30, slug, d, q),
      usageBreakdown(30, slug, d, q),
      // More than the page draws: the acts of the customer's own admin go.
      readActivity(`org_slug=${encodeURIComponent(slug)}&limit=50`, d),
    ]);
  } catch (e) {
    return {
      customer: null,
      error: e instanceof ConsoleUnconfigured ? "The Console is not configured." : "The Console did not answer.",
    };
  }
  const [list, cat, summary, keyRes, ledgerRes, usageRes, daysRes, brkRes, actRes] = res;
  if (list.status !== 200) return { customer: null, error: answered(list.status) };
  const org = (JSON.parse(list.body) as OrgList).organizations.find((o) => o.slug === slug);
  if (!org) return { customer: null, error: null };

  const plans = cat.status === 200 ? (JSON.parse(cat.body) as Catalog).plans : [];
  const members = got(summary, (b) => {
    // A Console from before the roster answers 200 with no `members`. That is
    // not "this customer has nobody".
    const rows = readMembers(b);
    return rows.length > 0 ? rows : null;
  });
  const usage = got(usageRes, (b) => {
    const view = b as Partial<OrgUsageView>;
    return {
      row: (view.rows ?? []).find((r) => r.slug === slug) ?? null,
      price: priceFrom(view.inrPerCredit, view.usdToInr),
      priceReported: "inrPerCredit" in view,
      drawsSince: view.drawsSince ?? null,
    };
  });
  return {
    customer: {
      org,
      plans,
      plansError: plansNotice(cat.status, plans.length),
      members,
      picture: got(summary, (b) => readSeatPicture(b, now.getTime())).value,
      lots: got(summary, (b) => readCreditLots(b) ?? null),
      keys: got(keyRes, readKeys),
      ledger: got(ledgerRes, readLedger),
      usage,
      // ⚠️ The chart is the decoration. A series that will not parse must not
      // hide the figures beside it.
      days: got(daysRes, (b) => (b as { days?: UsageDay[] }).days ?? []).value ?? [],
      breakdown: got(brkRes, readBreakdown),
      acts: got(actRes, (b) => staffActs(b, (members.value ?? []).map((m) => m.email), now)),
    },
    error: null,
  };
}
