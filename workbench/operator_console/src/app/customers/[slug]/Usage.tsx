// The Usage tab: how many people of this customer used AI, by day and by module.
//
// 🔴 Counts only. A name needs the right of USG-4, and it goes in Activity. The
// words are "used AI" and never "active": other use is not in these numbers.

import { BarChart } from "../../ui/BarChart";
import { Bar, Card, Figures, Notice, Stack } from "../../ui/Layout";
import { CountsFrom } from "../../ui/CountsFrom";
import { Period } from "../../ui/Period";
import { Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { formatDay } from "@/lib/format";
import { formatPct } from "@/lib/money";
import { knownSince, moduleWords, peopleFigures, peopleWords, type PeopleUse } from "@/lib/peopleUse";
import { todayIst, type UsageRange } from "@/lib/range";
import type { Got } from "./load";

const count = (n: number): string => n.toLocaleString("en-IN");

export default function Usage({
  slug,
  use,
  range,
  now,
  countsFrom = null,
}: {
  slug: string;
  use: Got<PeopleUse>;
  range: UsageRange;
  now: Date;
  /** The start date of this customer (OPC-8), so a cut count says so. */
  countsFrom?: string | null;
}) {
  const path = `/customers/${encodeURIComponent(slug)}`;
  const keep = { tab: "usage" };
  return (
    <>
      <Bar>
        <Period path={path} range={range} keep={keep} />
        <CountsFrom orgs={[{ counts_from: countsFrom }]} path={path} range={range} now={now} keep={keep} />
      </Bar>
      {use.value === null ? (
        <Notice tone="warn">The use did not load. {use.error}</Notice>
      ) : (
        <Counts use={use.value} range={range} now={now} />
      )}
    </>
  );
}

function Counts({ use, range, now }: { use: PeopleUse; range: UsageRange; now: Date }) {
  const today = todayIst(now);
  const from = (words: string, day: string | null) => (day ? `${words}, since ${formatDay(day, now)}` : words);
  const since = knownSince(use, range, today);
  const total = use.people;
  return (
    <Stack>
      <Card
        title="People who used AI"
        end={
          <span data-tip="Some automatic work and some AI buttons can count wrongly">
            <Toned tone="muted">Estimate</Toned>
          </span>
        }
      >
        <Figures
          items={peopleFigures(use, range, today).map((f) => ({
            label: from(f.label, f.since),
            value: f.people === null ? "Not known" : count(f.people),
            tip: "Different people who started AI",
          }))}
        />
      </Card>
      <Card title={from("Used AI per day", since)}>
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
      <Card title={from("AI use by module", since)} flush>
        <Table
          flush
          label="AI use by module"
          cols={[
            { label: "Module" },
            { label: "Used AI", num: true, tip: "People who started AI" },
            {
              label: "Share",
              num: true,
              tip: total === null ? "Not known" : `Of ${peopleWords(total)}. One person can use many modules`,
            },
            { label: "AI calls", num: true, tip: "By people and automatic" },
          ]}
          empty={total === null ? "Not known" : use.modules.length === 0 ? "None" : null}
        >
          {use.modules.map((m) => (
            <Row key={m.module ?? "unknown"}>
              <Cell>{m.module === null ? <Toned tone="muted">{moduleWords(null)}</Toned> : <Name>{moduleWords(m.module)}</Name>}</Cell>
              <Cell num>{count(m.people)}</Cell>
              <Cell num>{formatPct(total ? m.people / total : 0)}</Cell>
              <Cell num>{count(m.calls)}</Cell>
            </Row>
          ))}
        </Table>
      </Card>
    </Stack>
  );
}
