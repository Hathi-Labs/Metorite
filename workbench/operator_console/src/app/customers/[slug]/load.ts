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
  listOperators,
  listOrganizations,
  orgUsage,
  readActivity,
  readOperatorSession,
  usageActive,
  usageBreakdown,
  usageCalls,
  usageDaily,
  usagePeople,
  usageStatus,
} from "@/lib/console";
import { activeUsePath, readActiveUse, type ActiveUse } from "@/lib/activeUse";
import { readCalls, type Calls } from "@/lib/calls";
import { staffActs, staffEmails, type StaffAct } from "@/lib/customerActs";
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
import { notServed, readPeopleUse, totalsBefore, type PeopleUse } from "@/lib/peopleUse";
import { consoleQuery, rangeBefore, todayIst, type UsageRange } from "@/lib/range";
import { readWhoami, type Whoami } from "@/lib/whoami";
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
  days: Got<UsageDay[]>;
  breakdown: Got<UsageBreakdown>;
  acts: Got<StaffAct[]>;
  /** Who reads the page, or null. It decides which acts show, and no more. */
  who: Whoami | null;
  /** False: this Console does not serve the use, so there is no Usage tab. */
  hasUsage: boolean;
  /** Null: the Usage tab is not open, or there is none. */
  peopleUse: Got<PeopleUse> | null;
  /** The real use, for the Usage tab only. Null: this Console does not serve it. */
  activeUse: Got<ActiveUse> | null;
  /** Null: the Calls tab is not open. */
  calls: Got<Calls> | null;
};

type Res = { status: number; body: string };

const listOf = <T,>(v: unknown): T[] | null => (Array.isArray(v) ? (v as T[]) : null);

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

/** The page says only "did not load", so the reason goes in the log. It is one
 *  of the fixed sentences above, with no customer in it. */
function noted<T>(read: string, answer: Got<T>): Got<T> {
  if (answer.error !== null) console.warn(`operator.usage_read_failed read=${read} why="${answer.error}"`);
  return answer;
}

export async function loadCustomer(
  slug: string,
  authToken: string | undefined,
  range: UsageRange,
  now: Date,
  /** The Usage tab is open. Only then the page reads the counts. */
  onUsage = false,
  /** The query of the Calls tab, or null while another tab is open. */
  callsAsked: string | null = null,
): Promise<{ customer: Customer | null; error: string | null }> {
  // ⚠️ Every read carries the CALLER's session. One without it reaches the
  // Console as `breakglass`: past the role matrix, and logged on each view.
  const d = { authToken };
  const q = consoleQuery(range);
  // Its own catch: a new read that breaks must not take the page down.
  const people = (onUsage ? usagePeople(slug, d, q) : usageStatus(d)).catch(() => null);
  const active = onUsage ? usageActive(activeUsePath(slug, range), d).catch(() => null) : null;
  const calls = callsAsked === null ? null : usageCalls(slug, d, callsAsked).catch(() => null);
  // The same read for the window before. With no answer there is no change to
  // show. A period that ends in the future has no equal window to compare with.
  const today = todayIst(now);
  const earlier = async () => {
    const prior = rangeBefore(range, now);
    const res = await usagePeople(slug, d, consoleQuery({ ...range, from: prior.from, to: prior.to }));
    return totalsBefore(got(res, readPeopleUse).value, prior.from, today);
  };
  const before = onUsage && (range.to ?? today) <= today ? earlier().catch(() => null) : Promise.resolve(null);
  const me = readOperatorSession(d).catch(() => null);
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
      listOperators(d),
    ]);
  } catch (e) {
    return {
      customer: null,
      error: e instanceof ConsoleUnconfigured ? "The Console is not configured." : "The Console did not answer.",
    };
  }
  const [list, cat, summary, keyRes, ledgerRes, usageRes, daysRes, brkRes, actRes, staffRes] = res;
  // 🔴 A proxy can answer 200 with a page of its own. That is a failed read, and
  // it must not crash the page.
  const orgs = got(list, (b) => listOf<OrgList["organizations"][number]>((b as Partial<OrgList> | null)?.organizations));
  if (orgs.error !== null) return { customer: null, error: orgs.error };
  const org = orgs.value.find((o) => o?.slug === slug);
  if (!org) return { customer: null, error: null };

  const sold = got(cat, (b) => listOf<CatalogPlan>((b as Partial<Catalog> | null)?.plans));
  const plans = sold.value ?? [];
  const members = got(summary, (b) => {
    // A Console from before the roster answers 200 with no `members`. That is
    // not "this customer has nobody", and an empty list is.
    const raw = listOf<unknown>((b as { members?: unknown } | null)?.members);
    const rows = readMembers(b);
    return raw && (raw.length === 0 || rows.length > 0) ? rows : null;
  });
  const staff = got(staffRes, staffEmails);
  const [peopleRes, past, activeRes] = await Promise.all([people, before, active]);
  const meRes = await me;
  const callsRes = await calls;
  // A read that failed is not "off": the tab stays, and it says so.
  const hasUsage = peopleRes === null || !notServed(peopleRes);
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
      plansError: cat.status === 200 && sold.error ? `The price list is not readable. ${sold.error}` : plansNotice(cat.status, plans.length),
      members,
      picture: got(summary, (b) => readSeatPicture(b, now.getTime())).value,
      lots: got(summary, (b) => readCreditLots(b) ?? null),
      keys: got(keyRes, readKeys),
      ledger: got(ledgerRes, readLedger),
      usage,
      // 🔴 A failed read is "Not known". An empty series is "no use".
      days: got(daysRes, (b) => listOf<UsageDay>((b as { days?: unknown } | null)?.days)),
      breakdown: got(brkRes, readBreakdown),
      // 🔴 Without the roster or the staff list, an act of the customer's own
      // admin would show as ours. So all three reads must come.
      acts:
        members.value === null
          ? { value: null, error: members.error }
          : staff.value === null
            ? { value: null, error: staff.error }
            : got(actRes, (b) => staffActs(b, staff.value, members.value.map((m) => m.email), now)),
      who: meRes === null ? null : got(meRes, readWhoami).value,
      hasUsage,
      peopleUse:
        !onUsage || !hasUsage
          ? null
          : noted("people", peopleRes === null
            ? { value: null, error: "The Console did not answer." }
            : got(peopleRes, (b) => {
                const use = readPeopleUse(b);
                return use && { ...use, before: past };
              })),
      // Each of the two reads fails alone.
      activeUse:
        !onUsage || !hasUsage || (activeRes && notServed(activeRes))
          ? null
          : noted("active", activeRes === null
            ? { value: null, error: "The Console did not answer." }
            : got(activeRes, readActiveUse)),
      calls:
        calls === null
          ? null
          : !callsRes
            ? { value: null, error: "The Console did not answer." }
            : got(callsRes, readCalls),
    },
    error: null,
  };
}
