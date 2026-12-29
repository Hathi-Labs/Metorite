import { redirect } from "next/navigation";

import { ConsoleUnconfigured, listOrganizations, orgUsage, usageDaily } from "@/lib/console";
import { dayBars, fleetFacts, fleetMoney, moneyHref, rowMarks, spikeWords } from "@/lib/fleet";
import { partitionRoster, type OrgList, type OrgRow } from "@/lib/format";
import { formatCr, formatInr, formatPct } from "@/lib/money";
import { countsFromLine } from "@/lib/countsFrom";
import { consoleQuery, rangeFrom, todayIst } from "@/lib/range";
import { readProviderSpend } from "@/lib/read";
import { staffSession } from "@/lib/session";
import type { OrgUsageView, UsageDay } from "@/lib/usage";
import { BarChart } from "../ui/BarChart";
import { Bar, Card, Figures, Notice } from "../ui/Layout";
import Page, { Unconfigured } from "../ui/Page";
import { CountsFrom } from "../ui/CountsFrom";
import { Period } from "../ui/Period";
import { Toned } from "../ui/Status";
import { Tabs } from "../ui/Tabs";
import ByCustomer from "./ByCustomer";
import ByVendor from "./ByVendor";
import s from "./money.module.css";

export const dynamic = "force-dynamic";

// Money: do we earn? Four figures, one chart, and one table by customer or by
// vendor (WS-50, `operator_console_money.md`). `lib/fleet.ts` holds each rule.
//
// ⚠️ **Read HERE, with the caller's own token.** A shared token passes the role
// matrix, and these figures are of every customer. So they never go to the
// browser as a request that somebody can send again.
//
// 🔴 **A read that fails is SAID.** An empty table over a failed read says "no
// customer spent anything".

const WINDOW_DAYS = 30;

type View = Partial<OrgUsageView> & {
  silentSlugs?: string[];
  unbilledOrgs?: number;
  unbilledCallsTotal?: number;
  unbilledTokensTotal?: number;
};

type Reads = { orgs: OrgRow[]; usage: View | null; days: UsageDay[]; spikes: string[]; seriesError: string | null; errors: string[] };

async function readMoney(deps: { authToken?: string }, rangeQ: string): Promise<Reads> {
  const out: Reads = { orgs: [], usage: null, days: [], spikes: [], seriesError: null, errors: [] };
  try {
    const [orgRes, usageRes, seriesRes] = await Promise.all([
      listOrganizations(deps),
      orgUsage(WINDOW_DAYS, deps, rangeQ),
      usageDaily(WINDOW_DAYS, undefined, deps, rangeQ),
    ]);
    if (orgRes.status === 200) out.orgs = (JSON.parse(orgRes.body) as OrgList).organizations;
    else out.errors.push(`No customer list: the Console answered ${orgRes.status}.`);
    if (usageRes.status === 200) out.usage = JSON.parse(usageRes.body) as View;
    else out.errors.push(`No usage figures: the Console answered ${usageRes.status}.`);
    if (seriesRes.status === 200) {
      const series = JSON.parse(seriesRes.body) as { days?: UsageDay[]; spikes?: string[] };
      out.days = series.days ?? [];
      out.spikes = series.spikes ?? [];
    } else {
      out.seriesError = `No daily chart: the Console answered ${seriesRes.status}.`;
    }
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
    out.errors.push("The Customer Console is not configured on this deployment.");
  }
  return out;
}

export default async function MoneyPage({
  searchParams,
}: {
  searchParams: Promise<{ range?: string; from?: string; to?: string; older?: string; by?: string | string[] }>;
}) {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  const params = await searchParams;
  const byVendor = params.by === "vendor";
  const range = rangeFrom(params, new Date());
  const rangeQ = consoleQuery(range);
  const deps = { authToken: session.authToken };

  // The vendor bill is its own read, so it still shows when the others fail.
  const [spend, { orgs, usage, days, spikes, seriesError, errors }] = await Promise.all([
    byVendor ? readProviderSpend(deps, rangeQ) : null,
    readMoney(deps, rangeQ),
  ]);
  const ok = errors.length === 0;

  // 🔴 A Console before the range read ignores `from`, answers the last 30
  // days, and sends no `rangeFrom`. Never label 30 days as another period.
  const rangeIgnored = range.from !== null && usage !== null && !("rangeFrom" in usage);

  // 🔴 Deleted customers stay OUT of the totals, the same as on the customer
  // list, so the two pages quote one profit.
  const { roster, purged } = partitionRoster(orgs);
  const now = new Date();
  const fleet = fleetMoney(roster, usage, now);
  const { totals, price } = fleet;
  const silent = new Set(usage?.silentSlugs ?? []);
  const bySlug = new Map((usage?.rows ?? []).map((r) => [r.slug, r]));
  const marks = Object.fromEntries(roster.map((o) => [o.slug, rowMarks(bySlug.get(o.slug), silent.has(o.slug))]));
  const quiet = Object.values(marks).filter((m) => m.some((f) => f.key === "silent")).length;
  const unbilled = {
    orgs: usage?.unbilledOrgs ?? 0,
    calls: usage?.unbilledCallsTotal ?? 0,
    tokens: usage?.unbilledTokensTotal ?? 0,
  };
  const facts = fleetFacts(fleet, unbilled, quiet);
  const unusual = spikeWords(spikes);

  return (
    <Page title="Money" origin={spend?.origin ?? "live"} note={spend?.origin === "error" ? spend.note : undefined}>
      <Bar>
        <Period path="/money" range={range} keep={byVendor ? { by: "vendor" } : {}} />
        <CountsFrom orgs={roster} path="/money" range={range} now={now} keep={byVendor ? { by: "vendor" } : {}} />
      </Bar>
      {rangeIgnored && <Notice>This Console ignored the period. These are the last 30 days.</Notice>}
      {errors.map((e) => (
        <Notice key={e} tone="danger">
          {e}
        </Notice>
      ))}
      {ok && !price && (
        <Notice>
          {fleet.priceReported ? (
            <>
              No credit price, so no rupee figures. <a className={s.link} href="/ai">Set it in AI</a>.
            </>
          ) : (
            "This Console sends no credit price yet, so no rupee figures."
          )}
        </Notice>
      )}
      {ok && (
        <Card>
          <Figures
            items={[
              {
                label: "Profit",
                value: formatInr(totals.profit),
                tone: (totals.profit ?? 0) < 0 ? "danger" : null,
                tip: "We charged minus AI cost",
              },
              { label: "We charged", value: formatInr(totals.charged), tip: "Seats with a payment on record, and bought credits used" },
              {
                label: "AI cost",
                value: formatInr(totals.aiCost),
                tip: `What the AI vendors billed us${price ? ` at ₹${price.inrPerUsd} per $` : ""}`,
              },
              {
                label: "Margin",
                value: formatPct(totals.margin),
                tip: totals.aiMargin === null ? "Profit as a share of We charged" : `AI alone: ${formatPct(totals.aiMargin)}`,
              },
            ]}
          />
          {facts.length > 0 && (
            <div className={s.facts}>
              {facts.map((f) => (
                <span key={f.key} data-tip={f.tip}>
                  <Toned tone={f.tone}>{f.text}</Toned>
                </span>
              ))}
            </div>
          )}
          <h2 className={s.series}>
            Credits per day
            {unusual && (
              <span data-tip="Over 5 times the days before">
                <Toned tone="warn">{unusual}</Toned>
              </span>
            )}
          </h2>
          {seriesError ? (
            <Toned tone="warn">{seriesError}</Toned>
          ) : (
            <BarChart name="Credits per day" today={todayIst(now)} bars={dayBars(days, spikes)} format={formatCr} />
          )}
        </Card>
      )}
      <div className={s.tables}>
        <Tabs
          label="Money by"
          current={moneyHref(range, byVendor ? "vendor" : "customer")}
          tabs={[
            { href: moneyHref(range, "customer"), label: "Customers" },
            { href: moneyHref(range, "vendor"), label: "Vendors" },
          ]}
        />
        {/* A read that failed draws no table: the banner above says why. */}
        {spend && (spend.origin === "live" || spend.origin === "sample") && (
          <ByVendor spend={spend.data} allDates={!range.older && countsFromLine(roster, "/money", range, now) !== null} />
        )}
        {!spend && ok && (
          <ByCustomer rows={fleet.rows} deleted={fleetMoney(purged, usage, now).rows} marks={marks} price={price} now={now} />
        )}
      </div>
    </Page>
  );
}
