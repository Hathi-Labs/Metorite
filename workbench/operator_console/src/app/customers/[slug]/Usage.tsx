// The Usage tab: how many people of this customer used AI, by day and by module.
//
// 🔴 Counts only. A name needs the right of USG-4, and it goes in Activity. The
// words are "used AI" and never "active": other use is not in these numbers.

import { BarChart } from "../../ui/BarChart";
import { Bar, Card, Figures, Notice, Stack } from "../../ui/Layout";
import { Period } from "../../ui/Period";
import { Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { formatDay } from "@/lib/format";
import { formatPct } from "@/lib/money";
import { moduleWords, peopleFigures, peopleWords, type PeopleUse } from "@/lib/peopleUse";
import { todayIst, type UsageRange } from "@/lib/range";
import type { Got } from "./load";

const count = (n: number): string => n.toLocaleString("en-IN");

export default function Usage({
  slug,
  use,
  range,
  now,
}: {
  slug: string;
  use: Got<PeopleUse>;
  range: UsageRange;
  now: Date;
}) {
  return (
    <>
      <Bar>
        <Period path={`/customers/${encodeURIComponent(slug)}`} range={range} keep={{ tab: "usage" }} />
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
  // 🔴 An empty chart says "None", and that is false when a day is not known.
  const noBar = use.days.every((d) => !d.people) && use.days.some((d) => d.people === null);
  return (
    <Stack>
      <Card title="People who used AI" end={<Toned tone="muted">AI is only a part of the use</Toned>}>
        <Figures
          items={peopleFigures(use, range, todayIst(now)).map((f) => ({
            label: f.people !== null && f.since ? `${f.label}, since ${formatDay(f.since, now)}` : f.label,
            value: f.people === null ? "Not known" : count(f.people),
            tip: "Different people who started AI",
          }))}
        />
      </Card>
      <Card title="Used AI per day">
        {noBar ? (
          <Toned tone="muted">Not known</Toned>
        ) : (
          <BarChart
            name="People who used AI per day"
            bars={use.days.map((d) => {
              const label = formatDay(d.day, now);
              return { key: d.day, label, value: d.people ?? 0, tip: `${label}: ${peopleWords(d.people)}` };
            })}
            // Half a person is no mark of an axis.
            format={(n) => (Number.isInteger(n) ? count(n) : "")}
          />
        )}
      </Card>
      <Card title="AI use by module" flush>
        <Table
          flush
          label="AI use by module"
          cols={[
            { label: "Module" },
            { label: "Used AI", num: true, tip: "People who started AI. Automatic work counts in calls only" },
            {
              label: "Share",
              num: true,
              tip: use.people === null ? "Not known" : `Of ${peopleWords(use.people)}. One person can use many modules`,
            },
            { label: "AI calls", num: true },
          ]}
          empty={use.modules.length === 0 ? "None" : null}
        >
          {use.modules.map((m) => (
            <Row key={m.module ?? "unknown"}>
              <Cell>{m.module === null ? <Toned tone="muted">{moduleWords(null)}</Toned> : <Name>{moduleWords(m.module)}</Name>}</Cell>
              <Cell num muted={m.people === null}>{m.people === null ? "Not known" : count(m.people)}</Cell>
              <Cell num>{formatPct(m.people === null || use.people === null ? null : use.people > 0 ? m.people / use.people : 0)}</Cell>
              <Cell num>{count(m.calls)}</Cell>
            </Row>
          ))}
        </Table>
      </Card>
    </Stack>
  );
}
