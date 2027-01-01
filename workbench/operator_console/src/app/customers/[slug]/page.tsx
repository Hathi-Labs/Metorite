import { redirect } from "next/navigation";

import {
  formatDay,
  formatWhen,
  ledgerAdds,
  liveKeys,
  LEDGER_REASON_WORDS,
  LOT_SOURCE_LABEL,
  seatsOnOnePlan,
  seatsTotals,
  statusHelp,
  TOMBSTONE_RE,
} from "@/lib/format";
import { dangerSight } from "@/lib/dangerActs";
import { callsQuery, filterFrom } from "@/lib/calls";
import { creditsOf } from "@/lib/fleet";
import { dateFact, estimateWhy, needs, perDayTip, planFact, statusWords, tabFrom, tabHref, TABS } from "@/lib/lifecycle";
import { customerMoney, daysLeftLabel, formatCr, formatInr, seatMoneyInr } from "@/lib/money";
import { rangeFrom } from "@/lib/range";
import { isDeleted } from "@/lib/roster";
import { seatCountPlans } from "@/lib/seatTiers";
import { staffSession } from "@/lib/session";
import { readStamps } from "@/lib/stamps";
import { lifecycleTone } from "@/lib/tone";
import { runwayTone } from "@/lib/usage";
import styles from "../../customers.module.css";
import { Card, Fact, Facts, Notice, PageHead, Stack } from "../../ui/Layout";
import Page from "../../ui/Page";
import { Stamp, Stamps } from "../../ui/Stamp";
import { Status } from "../../ui/Status";
import { Cell, Row, Table } from "../../ui/Table";
import { Tabs } from "../../ui/Tabs";
import { AccountDanger, HeadActs, RenameAct } from "./HeadActs";
import CallsTab from "./Calls";
import { loadCustomer, type Customer } from "./load";
import Overview from "./Overview";
import People from "./People";
import SeatCount from "./SeatCount";
import Usage from "./Usage";

export const dynamic = "force-dynamic";

const BACK = { href: "/", label: "Customers" };

export default async function CustomerPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const gate = await staffSession();
  if (!gate.configured) redirect("/");
  if (!gate.ok) redirect("/login");

  const { slug } = await params;
  const sp = await searchParams;
  const asked = tabFrom(sp.tab);
  const now = new Date();
  const range = rangeFrom(sp, now);
  const filter = filterFrom(sp);
  const { customer, error } = await loadCustomer(slug, gate.authToken, range, now, asked === "usage", asked === "calls" ? callsQuery(range, filter) : null);
  if (!customer) {
    return (
      <Page back={BACK} origin="live">
        <Notice tone={error ? "danger" : "warn"}>{error ?? `No customer “${slug}”.`}</Notice>
      </Page>
    );
  }

  const { org, usage, plans, plansError, picture, members, peopleUse, activeUse } = customer;
  // Off, or a Console from before it: no Usage tab, and its address opens the overview.
  const tabs = TABS.filter((t) => t.key !== "usage" || customer.hasUsage);
  const tab = tabs.some((t) => t.key === asked) ? asked : "overview";
  // Every money figure of this customer, computed once.
  const money = usage.value?.row
    ? customerMoney({
        row: usage.value.row,
        price: usage.value.price,
        seatsMonthlyInr: seatMoneyInr(org),
        seatsBought: seatsOnOnePlan(org.seats),
        windowDays: range.days,
        drawsSince: usage.value.drawsSince,
        now,
      })
    : null;
  const sight = dangerSight(customer.who);
  const account = { slug: org.slug, name: org.name, status: org.status, subscription: org.subscription_status };
  const plan = planFact(org);
  const seats = seatsTotals(org.seats);
  const date = dateFact(org, now);
  const need = needs(org, now, usage.value?.row ?? null);
  const purged = TOMBSTONE_RE.test(org.slug);
  const left = creditsOf({ org, money });
  const profit = money?.profit ?? null;
  // The list colours the credits by the same rule.
  const runway = money ? runwayTone(money.daysLeft.days) : null;

  const stamps = await readStamps(
    [{ kind: "org", id: org.id ?? "" }, ...liveKeys(customer.keys.value ?? []).map((k) => ({ kind: "org_key", id: k.prefix }))],
    { authToken: gate.authToken },
  );

  const page = (
    <Page back={BACK} origin="live">
      <PageHead title={org.name}>
        {/* The tenant half of a deleted customer is gone, or it goes next. */}
        {!isDeleted(org) && <RenameAct slug={org.slug} name={org.name} />}
        <span data-tip={statusHelp(org.status) || undefined}>
          <Status tone={isDeleted(org) ? "off" : lifecycleTone(org.status)}>{statusWords(org)}</Status>
        </span>
        <span className={styles.slug}>{org.slug}</span>
        {org.id && <Stamp kind="org" id={org.id} />}
        <HeadActs
          org={account}
          canMove={sight.account}
          plans={plans}
          plansError={plansError}
          price={usage.value?.price ?? null}
          asked={org.credit_request?.credits ?? null}
        />
      </PageHead>

      <Facts
        need={
          need.length > 0 && (
            <span className={styles.needs}>
              {need.map((n) => (
                <Status key={n.text} tone={n.tone}>
                  {n.text}
                </Status>
              ))}
            </span>
          )
        }
      >
        <Fact label="Plan" tone={plan.tone} small={plan.small}>
          {plan.value}
        </Fact>
        <Fact label="Seats" tip="Used / bought" tone={seats?.oversubscribed ? "warn" : null}>
          {seats ? `${seats.assigned} / ${seats.purchased}` : "None"}{" "}
          {!purged && (
            <SeatCount slug={org.slug} seats={org.seats} plans={seatCountPlans(plans, picture)} plansError={plansError} />
          )}
        </Fact>
        <Fact
          label="Credits left"
          tip={perDayTip(money)}
          tone={left !== null && left < 0 ? "danger" : runway === "danger" || runway === "warn" ? runway : null}
          small={
            money === null
              ? null
              : money.owed.value !== null && money.owed.value > 0
                ? `${formatInr(money.owed.value)} owed`
                : daysLeftLabel(money.daysLeft)
          }
        >
          {left === null ? "Not known" : formatCr(left)}
        </Fact>
        <Fact
          label={`Profit, ${range.label.replace(/^last (\d+) days$/, "$1d")}`}
          tip="What we charged, less the AI cost"
          tone={profit?.value != null && profit.value < 0 ? "danger" : null}
          small={
            profit?.value == null ? (
              "not known"
            ) : profit.estimated ? (
              <span data-tip={estimateWhy(money?.estimateNotes ?? [])}>estimate</span>
            ) : null
          }
        >
          {formatInr(profit?.value ?? null)}
        </Fact>
        <Fact label={date.label} small={date.small}>
          {date.value}
        </Fact>
      </Facts>

      <Tabs
        label="Customer"
        current={tabHref(org.slug, tab, sp)}
        tabs={tabs.map((t) => ({ href: tabHref(org.slug, t.key, sp), label: t.label }))}
      />

      {customer.who === null && <Notice tone="warn">Your role is not known. Some acts do not show. Reload the page.</Notice>}

      {tab === "overview" && (
        <>
          <Overview customer={customer} money={money} range={range} now={now} />
          <AccountDanger org={account} canMove={sight.account} />
        </>
      )}
      {tab === "billing" && <Billing customer={customer} now={now} />}
      {tab === "people" && (
        <People
          slug={org.slug}
          plans={plans}
          members={members.value ?? []}
          membersError={members.error}
          seats={org.seats}
          picture={picture}
          sight={sight}
        />
      )}
      {tab === "usage" && peopleUse && <Usage countsFrom={org.counts_from} slug={org.slug} use={peopleUse} active={activeUse} range={range} now={now} />}
      {tab === "calls" && customer.calls && <CallsTab countsFrom={org.counts_from} slug={org.slug} got={customer.calls} range={range} filter={filter} now={now} />}
    </Page>
  );
  return <Stamps data={stamps}>{page}</Stamps>;
}

/** Where the credits came from, and each change of the balance. */
function Billing({ customer, now }: { customer: Customer; now: Date }) {
  const { lots, ledger, plansError } = customer;
  return (
    <Stack>
      {plansError && <Notice tone="warn">{plansError}</Notice>}
      <Card title="Credits by source" flush>
        <Table
          flush
          label="Credits by source"
          cols={[
            // Credits do not expire (owner decision, H-135).
            { label: "Source", tip: "Free credits burn first" },
            { label: "Left", num: true },
            { label: "Of", num: true },
            { label: "Paid", num: true },
          ]}
          empty={lots.error ?? (lots.value?.length ? null : "None")}
        >
          {lots.value?.map((lot) => (
            <Row key={lot.id}>
              <Cell>{LOT_SOURCE_LABEL[lot.source] ?? lot.source}</Cell>
              <Cell num>{formatCr(Number(lot.remaining) || 0)}</Cell>
              <Cell num muted>
                {formatCr(Number(lot.credits) || 0)}
              </Cell>
              {/* 🔴 NULL and "0" are different facts: nobody paid, or somebody
                  paid nothing. A bought lot with no price is a gap. */}
              <Cell num muted={lot.pricePaidInr === null} tone={lot.pricePaidInr === null && lot.source === "purchase" ? "warn" : null}>
                {lot.pricePaidInr !== null
                  ? formatInr(Number(lot.pricePaidInr))
                  : lot.source === "purchase"
                    ? "Not recorded"
                    : "Free"}
              </Cell>
            </Row>
          ))}
        </Table>
      </Card>
      {/* A bank transfer is checked here before somebody adds its credits. */}
      <Card title="History" flush>
        <Table
          flush
          label="Credit history"
          cols={[{ label: "Date" }, { label: "Event" }, { label: "Reference" }, { label: "Credits", num: true }]}
          empty={ledger.error ?? (ledger.value?.length ? null : "None")}
        >
          {ledger.value?.map((row, i) => (
            <Row key={`${row.created_at}-${i}`}>
              <Cell tip={formatWhen(row.created_at, now)}>{formatDay(row.created_at, now)}</Cell>
              <Cell>{LEDGER_REASON_WORDS[row.reason] ?? row.reason}</Cell>
              <Cell mono>{row.ref}</Cell>
              <Cell num tone={ledgerAdds(row) ? "ok" : null}>
                {ledgerAdds(row) ? "+" : ""}
                {formatCr(Number(row.delta) || 0)}
              </Cell>
            </Row>
          ))}
        </Table>
      </Card>
    </Stack>
  );
}
