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
import { moduleWords, peopleWords, type PeopleUse } from "@/lib/peopleUse";
import type { UsageRange } from "@/lib/range";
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
        <Counts use={use.value} now={now} />
      )}
    </>
  );
}

function Counts({ use, now }: { use: PeopleUse; now: Date }) {
  const none = use.modules.length === 0 && use.unprovedCalls === 0;
  return (
    <Stack>
      <Card title="People who used AI" end={<Toned tone="muted">AI is only a part of the use</Toned>}>
        <Figures
          items={[
            { label: "Last 7 days", value: count(use.people7), tip: "Different people, today included" },
            { label: "Last 30 days", value: count(use.people30), tip: "Different people, today included" },
          ]}
        />
      </Card>
      <Card title="Used AI per day">
        <BarChart
          name="People who used AI per day"
          bars={use.days.map((d) => {
            const label = formatDay(d.day, now);
            return { key: d.day, label, value: d.people, tip: `${label}: ${peopleWords(d.people)}` };
          })}
          // Half a person is no mark of an axis.
          format={(n) => (Number.isInteger(n) ? count(n) : "")}
        />
      </Card>
      <Card title="AI use by module" flush>
        <Table
          flush
          label="AI use by module"
          cols={[
            { label: "Module" },
            { label: "Used AI", num: true, tip: "Different people in this period" },
            { label: "Share", num: true, tip: `Of ${peopleWords(use.people)}. One person can use many modules` },
            { label: "AI calls", num: true },
          ]}
          empty={none ? "None" : null}
        >
          {use.modules.map((m) => (
            <Row key={m.module ?? "unknown"}>
              <Cell>{m.module === null ? <Toned tone="muted">{moduleWords(null)}</Toned> : <Name>{moduleWords(m.module)}</Name>}</Cell>
              <Cell num>{count(m.people)}</Cell>
              <Cell num>{formatPct(use.people > 0 ? m.people / use.people : null)}</Cell>
              <Cell num>{count(m.calls)}</Cell>
            </Row>
          ))}
          <Row>
            <Cell tip="No proved person, such as a job">
              <Toned tone="muted">Not proved</Toned>
            </Cell>
            <Cell num muted>—</Cell>
            <Cell num muted>—</Cell>
            <Cell num>{count(use.unprovedCalls)}</Cell>
          </Row>
        </Table>
      </Card>
    </Stack>
  );
}
