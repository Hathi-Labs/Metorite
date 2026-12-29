// The Overview tab: the use of AI by day, by app and by person, and beside it
// the money, the details, the keys and the last acts of our staff.
//
// Every number comes from `lib/money.ts`, and every judgement from
// `lib/usage.ts`. So this page and Money never quote two figures for one
// customer.

import { Fragment, type ReactNode } from "react";

import type { Bar as ChartBar } from "../../ui/BarChart";
import { BarChart } from "../../ui/BarChart";
import { Bar, Card, Notice, Pairs, Stack, Two } from "../../ui/Layout";
import { CountsFrom } from "../../ui/CountsFrom";
import { Period } from "../../ui/Period";
import { Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { formatDay, type MemberRow } from "@/lib/format";
import { estimateWhy, paysBy } from "@/lib/lifecycle";
import { formatCr, formatInr, formatPct, formatUsdPlain, rowMoney, type CustomerMoney, type Price } from "@/lib/money";
import { todayIst, type UsageRange } from "@/lib/range";
import { appWords, breakdownCut, customerUsageState, hasUnbilled, type UsageDay } from "@/lib/usage";
import styles from "../../customers.module.css";
import Keys from "./Keys";
import type { Customer } from "./load";

export default function Overview({
  customer,
  money,
  range,
  now,
}: {
  customer: Customer;
  money: CustomerMoney | null;
  range: UsageRange;
  now: Date;
}) {
  const { org, usage, days, breakdown, keys, members, acts } = customer;
  const price = usage.value?.price ?? null;
  return (
    <>
      <Bar>
        <Period path={`/customers/${encodeURIComponent(org.slug)}`} range={range} />
        <CountsFrom orgs={[org]} path={`/customers/${encodeURIComponent(org.slug)}`} range={range} now={now} />
      </Bar>
      {usage.error ? (
        <Notice tone="warn">The money did not load. {usage.error}</Notice>
      ) : usage.value && !price ? (
        <Notice tone="warn">
          {/* Two causes, and only one of them is fixed on the AI page. */}
          {usage.value.priceReported ? <a href="/ai">No credit price is saved</a> : "This Console does not send the credit price"}
        </Notice>
      ) : null}
      <Two
        side={
          <>
            <MoneyCard customer={customer} money={money} />
            <Card title="Details">
              <Pairs
                items={[
                  ["Owner", owners(members.value, members.error)],
                  ["Pays by", paysBy(org.provider)],
                ]}
              />
            </Card>
            <Keys slug={org.slug} keys={keys.value} error={keys.error} now={now} />
            <Card title="Activity">
              <ul className={styles.lines}>
                {acts.error && <li><Toned tone="warn">Not known. {acts.error}</Toned></li>}
                {acts.value?.length === 0 && <li><Toned tone="muted">None</Toned></li>}
                {acts.value?.map((a) => (
                  <li key={a.id}>
                    <span>
                      {a.words}
                      <small>
                        {a.who}, {a.when}
                      </small>
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          </>
        }
      >
        <Card title="Credits per day">
          {days.value === null ? (
            <Toned tone="warn">Not known. {days.error}</Toned>
          ) : (
            <BarChart name="Credits per day" today={todayIst(now)} bars={bars(days.value, now)} format={formatCr} />
          )}
        </Card>
        {breakdown.value === null ? (
          <Card title="AI by app">
            <Toned tone="warn">Not known. {breakdown.error}</Toned>
          </Card>
        ) : (
          <Stack>
            <Split
              title="AI by app"
              first="App"
              cut={breakdownCut(breakdown.value.apps.length, breakdown.value.appsTotal)}
              money={money}
              price={price}
              rows={breakdown.value.apps.flatMap((a) => [
                { key: `app:${a.app}`, name: appWords(a.app), part: a, child: false },
                // One agent is the whole app, so its row would repeat it.
                ...(a.agents.length > 1
                  ? a.agents.map((g) => ({ key: `${a.app}:${g.agent}`, name: appWords(g.agent), part: g, child: true }))
                  : []),
              ])}
            />
            {breakdown.value.members === null ? (
              <Card title="AI by person">
                <Toned tone="muted">The names are not shown here.</Toned>
              </Card>
            ) : (
              <Split
                title="AI by person"
                first="Person"
                cut={breakdownCut(breakdown.value.members.length, breakdown.value.membersTotal)}
                money={money}
                price={price}
                rows={breakdown.value.members.map((m) => ({ key: m.member, name: m.member === "unattributed" ? UNKNOWN : m.member, part: m, child: false }))}
              />
            )}
          </Stack>
        )}
      </Two>
    </>
  );
}

/** What they paid us and what they cost us, for the chosen period. */
function MoneyCard({ customer, money }: { customer: Customer; money: CustomerMoney | null }) {
  if (customer.usage.error) return null;
  const row = customer.usage.value?.row ?? null;
  const { days } = customer;
  const state = customerUsageState(row, days.value ?? []);
  if (state.kind !== "full" || !money) {
    return (
      <Card title="Money">
        {/* H-76: the list of customers stops at a page. A customer below the
            cut made calls, and "none" would be false. */}
        {state.kind === "truncated" ? (
          <Toned tone="warn">Not known. Below the cut of the list.</Toned>
        ) : days.value === null ? (
          <Toned tone="warn">Not known. {days.error}</Toned>
        ) : (
          <Toned tone="muted">No AI use</Toned>
        )}
      </Card>
    );
  }
  const use = state.row;
  const about = (f: { value: number | null; estimated: boolean }, tip: string, why = estimateWhy(money.estimateNotes)): ReactNode => (
    <>
      <span data-tip={tip}>{formatInr(f.value)}</span>
      {f.estimated && f.value !== null && (
        <span data-tip={why}>
          <Toned tone="muted"> estimate</Toned>
        </span>
      )}
    </>
  );
  const items: [string, ReactNode][] = [
    ["We charged", about(money.charged, `Seats ${formatInr(money.seats.value)}. Credits ${formatInr(money.paidCredits.value)}`)],
    ["AI cost", about(money.aiCost, `${formatUsdPlain(Number(use.costUsd) || 0)} billed by vendors`)],
    ["Margin", formatPct(money.margin.value)],
    ["AI calls", use.calls.toLocaleString("en-IN")],
    ["Credits used", formatCr(money.creditsUsed)],
  ];
  if (money.givenAway.value) {
    items.push(["Given away", about(money.givenAway, "The AI cost of free credits", "Shared out by credits")]);
  }
  if (use.refusals > 0) items.push(["Refused", <Toned key="r" tone="warn">{plural(use.refusals)}</Toned>]);
  // 🔴 One is enough to show. We paid the vendor and did not charge.
  if (hasUnbilled(use)) {
    items.push(["Not billed", (
      <span key="u" data-tip={`About ${(use.unbilledTokens ?? 0).toLocaleString("en-IN")} tokens`}>
        <Toned tone="danger">{plural(use.unbilledCalls ?? 0)}</Toned>
      </span>
    )]);
  }
  return (
    <Card title="Money">
      <Pairs items={items} />
    </Card>
  );
}

const plural = (n: number): string => `${n.toLocaleString("en-IN")} ${n === 1 ? "call" : "calls"}`;

const UNKNOWN = appWords("unattributed");

type Line = { key: string; name: string; part: { calls: number; credits: string; costUsd: string }; child: boolean };

/** The same columns, by app or by person. */
function Split({
  title,
  first,
  rows,
  cut,
  money,
  price,
}: {
  title: string;
  first: string;
  rows: Line[];
  cut: string | null;
  money: CustomerMoney | null;
  price: Price | null;
}) {
  const known = money !== null && price !== null;
  return (
    <Card title={title} flush>
      <Table
        flush
        label={title}
        cols={[
          { label: first },
          { label: "Calls", num: true },
          { label: "Credits", num: true },
          // Seats are not split by app, so this is the AI part only.
          { label: "Charged for AI", num: true, tip: "Estimate. Credits at their average price. No seats." },
          { label: "AI cost", num: true, tip: "What the vendors billed us" },
          { label: "Margin", num: true, tip: "At the price of a bought credit" },
        ]}
        empty={rows.length ? null : "None"}
        foot={
          rows.length > 0 && (
            <>
              {cut && <span>{cut}</span>}
              <span>{known ? "Charged is an estimate" : "Rupees not known"}</span>
            </>
          )
        }
      >
        {rows.map((r) => {
          const m = money ? rowMoney(r.part, money, price) : { charged: null, aiCost: null, margin: null };
          return (
            <Row key={r.key} child={r.child}>
              <Cell>
                {/* A gap has a name: some caller does not say who it is. */}
                {r.name === UNKNOWN ? <Toned tone="muted">{UNKNOWN}</Toned> : r.child ? r.name : <Name>{r.name}</Name>}
              </Cell>
              <Cell num>{r.part.calls.toLocaleString("en-IN")}</Cell>
              <Cell num>{formatCr(Number(r.part.credits) || 0)}</Cell>
              <Cell num>{formatInr(m.charged)}</Cell>
              <Cell num>{formatInr(m.aiCost)}</Cell>
              <Cell num tone={m.margin !== null && m.margin < 0 ? "danger" : null}>
                {formatPct(m.margin)}
              </Cell>
            </Row>
          );
        })}
      </Table>
    </Card>
  );
}

function bars(days: UsageDay[], now: Date): ChartBar[] {
  return days.map((d) => {
    const label = formatDay(d.day, now);
    const n = Number(d.credits) || 0;
    return { key: d.day, label, value: n, tip: `${label}: ${formatCr(n)} credits, ${d.calls} calls` };
  });
}

function owners(members: MemberRow[] | null, error: string | null): ReactNode {
  if (error || !members) return <Toned tone="warn">Not known</Toned>;
  const list = members.filter((m) => m.role === "owner" && m.status !== "removed").map((m) => m.email);
  if (!list.length) return <Toned tone="warn">None</Toned>;
  return list.map((e) => (
    <span key={e} className={styles.email}>
      {address(e)}
    </span>
  ));
}

/** An address that a narrow column breaks after its "@" or at a dot, and never
 *  in the middle of a word. */
function address(email: string): ReactNode {
  return email.split(/(?<=@)|(?=\.)/).map((part, i) => (
    <Fragment key={i}>
      {i > 0 && <wbr />}
      {part}
    </Fragment>
  ));
}
