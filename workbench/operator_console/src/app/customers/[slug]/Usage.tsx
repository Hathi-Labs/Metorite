// The Usage tab: the real use of this customer, then how many people used AI.
//
// 🔴 Counts only. A name needs the right of USG-4, and it goes in Activity. The
// words of the AI cards are "used AI" and never "active": other use is not in them.

import { BarChart } from "../../ui/BarChart";
import { CountsFrom } from "../../ui/CountsFrom";
import { Icon } from "../../ui/Icon";
import { Card, Stack } from "../../ui/Layout";
import { Period } from "../../ui/Period";
import { Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { formatDay } from "@/lib/format";
import { formatPct } from "@/lib/money";
import { figures, knownSince, moduleIcon, moduleWords, peopleWords, type PeopleUse } from "@/lib/peopleUse";
import { todayIst, type UsageRange } from "@/lib/range";
import type { ActiveUse } from "@/lib/activeUse";
import { aiIsAbove } from "@/lib/realUse";
import type { Got } from "./load";
import { Lost } from "./Lost";
import RealUse from "./RealUse";
import u from "./usage.module.css";

const count = (n: number): string => n.toLocaleString("en-IN");

export default function Usage({
  slug,
  use,
  active = null,
  range,
  now,
  countsFrom = null,
}: {
  slug: string;
  use: Got<PeopleUse>;
  /** Null: this Console has no read for it. The tab then holds the AI cards only. */
  active?: Got<ActiveUse> | null;
  range: UsageRange;
  now: Date;
  /** The start date of this customer (OPC-8), so a cut count says so. */
  countsFrom?: string | null;
}) {
  const path = `/customers/${encodeURIComponent(slug)}`;
  const keep = { tab: "usage" };
  const estimate = (
    <span className={u.mark} data-tip="Some automatic work and some AI buttons can count wrongly">
      Estimate
    </span>
  );
  return (
    <>
      <div className={u.bar}>
        <Period path={path} range={range} keep={keep} />
        <CountsFrom orgs={[{ counts_from: countsFrom }]} path={path} range={range} now={now} keep={keep} />
        {!active && estimate}
      </div>
      {active && (
        <>
          <RealUse use={active} range={range} now={now} countsFrom={countsFrom} />
          <div className={`${u.bar} ${u.next}`}>
            <h2 className={u.section}>AI use</h2>
            {estimate}
          </div>
          {active.value && use.value && aiIsAbove(active.value, use.value) && (
            <p className={u.line}>More people used AI than were active. AI use is an estimate, and real use is measured.</p>
          )}
        </>
      )}
      {use.value === null ? (
        <Lost what="AI use" />
      ) : (
        <Counts use={use.value} range={range} now={now} />
      )}
    </>
  );
}

function Counts({ use, range, now }: { use: PeopleUse; range: UsageRange; now: Date }) {
  const today = todayIst(now);
  const since = knownSince(use, range, today);
  const from = (words: string) => (since ? `${words}, since ${formatDay(since, now)}` : words);
  const total = use.people;
  return (
    <Stack>
      <div className={u.top}>
        <dl className={u.figures}>
          {figures(use, range, today).map((f) => (
            <div key={f.key}>
              <dt data-tip={f.tip}>{from(f.label)}</dt>
              <dd className={f.value === "Not known" ? u.unknown : undefined}>{f.value}</dd>
              {f.change && (
                <dd className={u.change} data-way={f.change.way} data-tip={f.change.tip}>
                  {f.change.way !== "same" && <Icon name={f.change.way} size={14} />}
                  {f.change.words}
                </dd>
              )}
            </div>
          ))}
        </dl>
        <Card title={from("Used AI per day")}>
          {total === null ? (
            <Toned tone="muted">Not known</Toned>
          ) : (
            <BarChart
              name="People who used AI per day"
              bars={use.days.map((d) => {
                const label = formatDay(d.day, now);
                return { key: d.day, label, value: d.people, tip: `${label}: ${peopleWords(d.people)}` };
              })}
              // Half a person is no mark of an axis.
              format={(n) => (Number.isInteger(n) ? count(n) : "")}
            />
          )}
        </Card>
      </div>
      <Card title={from("AI use by module")} flush>
        <div className={u.modules}>
        <Table
          flush
          label="AI use by module"
          cols={[
            { label: "Module" },
            { label: "Used AI", num: true, tip: "People who started AI" },
            { label: "Share of people", tip: total === null ? "Not known" : `Of ${peopleWords(total)}. One person can use many modules` },
            { label: "AI calls", num: true, tip: "By people and automatic" },
          ]}
          empty={total === null ? "Not known" : use.modules.length === 0 ? "None" : null}
        >
          {use.modules.map((m) => {
            const share = total ? m.people / total : 0;
            return (
              <Row key={m.module ?? "unknown"}>
                <Cell>
                  <span className={u.module}>
                    <i>
                      <Icon name={moduleIcon(m.module)} />
                    </i>
                    {m.module === null ? <Toned tone="muted">{moduleWords(null)}</Toned> : <Name>{moduleWords(m.module)}</Name>}
                  </span>
                </Cell>
                <Cell num>{count(m.people)}</Cell>
                <Cell>
                  <span className={u.share}>
                    <span className={u.track} aria-hidden="true">
                      <i style={{ width: `${Math.min(100, share * 100)}%` }} />
                    </span>
                    <span>{formatPct(share)}</span>
                  </span>
                </Cell>
                <Cell num>{count(m.calls)}</Cell>
              </Row>
            );
          })}
        </Table>
        </div>
        {/* A call with no proof of its person looks the same as an automatic one. */}
        {use.modules.some((m) => m.people === 0 && m.calls > 0) && (
          <p className={u.foot}>Some AI calls run with no person, or the person is not known.</p>
        )}
      </Card>
    </Stack>
  );
}
