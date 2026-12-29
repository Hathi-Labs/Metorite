// The real use of one customer (operator_usage_analytics.md, USG-3): active
// people, time, modules and acts. The first part of the Usage tab.
//
// 🔴 Counts only, and no name. What nobody measured says "Not measured", and
// never 0. A 0 is a day that the box did report.

import { BarChart } from "../../ui/BarChart";
import { Icon } from "../../ui/Icon";
import { Card, Stack } from "../../ui/Layout";
import { Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { actWords, minutesWords, shareWords, type ActiveUse } from "@/lib/activeUse";
import { formatDay } from "@/lib/format";
import { moduleIcon, moduleWords, peopleWords } from "@/lib/peopleUse";
import { todayIst, type UsageRange } from "@/lib/range";
import { activeFigures, activeSince, lostOfPeriod, stateWords, totalTime } from "@/lib/realUse";
import type { Got } from "./load";
import { Lost } from "./Lost";
import u from "./usage.module.css";

const count = (n: number): string => n.toLocaleString("en-IN");
const NONE = "Not measured";

export default function RealUse({
  use,
  range,
  now,
  countsFrom,
}: {
  use: Got<ActiveUse>;
  range: UsageRange;
  now: Date;
  countsFrom: string | null;
}) {
  const state = use.value && stateWords(use.value, countsFrom, now);
  return (
    <>
      <h2 className={u.section}>
        Real use
        {state && <Toned tone={use.value?.tracking === "stopped" ? "warn" : "muted"}>{state}</Toned>}
      </h2>
      {use.value === null ? (
        <Lost what="Real use" />
      ) : (
        use.value.since !== null && <Cards use={use.value} range={range} now={now} />
      )}
    </>
  );
}

function Cards({ use, range, now }: { use: ActiveUse; range: UsageRange; now: Date }) {
  const since = activeSince(use, range, todayIst(now));
  const from = (words: string) => (since ? `${words}, since ${formatDay(since, now)}` : words);
  const total = totalTime(use);
  const missing = lostOfPeriod(use);
  // A period with no measured day at all is not a period with no use.
  const measured = use.days.some((d) => d.people !== null);
  const empty = (rows: unknown[]) => (!measured ? NONE : rows.length === 0 ? "None" : null);
  return (
    <Stack>
      <div className={u.top}>
        <dl className={u.figures}>
          {activeFigures(use, range, now).map((f) => (
            <div key={f.days}>
              <dt data-tip={f.tip}>{f.label}</dt>
              <dd className={f.value === null ? u.unknown : undefined}>{f.value ?? NONE}</dd>
              {f.note && <dd className={u.change}>{f.note}</dd>}
              {f.change && (
                <dd className={u.change} data-way={f.change.way} data-tip={f.change.tip}>
                  {f.change.way !== "same" && <Icon name={f.change.way} size={14} />}
                  {f.change.words}
                </dd>
              )}
            </div>
          ))}
        </dl>
        <Card
          title={from("Active people per day")}
          end={measured && missing && <span className={u.end}>{missing}</span>}
        >
          {measured ? (
            <BarChart
              today={todayIst(now)}
              name="Active people per day"
              bars={use.days.map((d) => {
                const label = formatDay(d.day, now);
                return { key: d.day, label, value: d.people, tip: `${label}: ${peopleWords(d.people ?? 0)}` };
              })}
              // Half a person is no mark of an axis.
              format={(n) => (Number.isInteger(n) ? count(n) : "")}
            />
          ) : (
            <Toned tone="muted">{NONE}</Toned>
          )}
        </Card>
      </div>
      <div className={u.pair}>
        <Card title={from("Use by module")} end={total && <span className={u.end} data-tip="All time in the period. An estimate">{total}</span>} flush>
          <div className={u.modules}>
            <Table
              flush
              label="Use by module"
              cols={[
                { label: "Module" },
                { label: "People", num: true, tip: "People who opened it" },
                { label: "Share of time", tip: "An estimate" },
                { label: "Time, about", num: true, tip: "An estimate" },
              ]}
              empty={empty(use.modules)}
            >
              {use.modules.map((m) => (
                <Row key={m.module}>
                  <Cell>
                    <span className={u.module}>
                      <i>
                        <Icon name={moduleIcon(m.module)} />
                      </i>
                      <Name>{moduleWords(m.module)}</Name>
                    </span>
                  </Cell>
                  <Cell num>{m.people === null ? "Not known" : count(m.people)}</Cell>
                  <Cell>
                    <span className={u.share}>
                      <span className={u.track} aria-hidden="true">
                        <i style={{ width: `${(m.share ?? 0) * 100}%` }} />
                      </span>
                      <span>{shareWords(m.share).replace("under ", "< ")}</span>
                    </span>
                  </Cell>
                  <Cell num>
                    <span data-tip={`Opened ${count(m.visits)} ${m.visits === 1 ? "time" : "times"}`}>{minutesWords(m.minutes).replace("about ", "")}</span>
                  </Cell>
                </Row>
              ))}
            </Table>
          </div>
        </Card>
        <Card title={from("What people did")} flush>
          <Table
            flush
            label="What people did"
            cols={[{ label: "Act" }, { label: "Times", num: true }, { label: "People", num: true }]}
            empty={empty(use.acts)}
          >
            {use.acts.map((a) => (
              <Row key={a.act}>
                <Cell>
                  <Name>{actWords(a.act)}</Name>
                </Cell>
                <Cell num>{count(a.count)}</Cell>
                <Cell num>{a.people === null ? "Not known" : count(a.people)}</Cell>
              </Row>
            ))}
          </Table>
        </Card>
      </div>
    </Stack>
  );
}
