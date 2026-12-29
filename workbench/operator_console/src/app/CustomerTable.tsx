"use client";

// The list of customers. The page reads, and this component looks: a server
// component cannot hold the text of a filter.
//
// ⚠️ Every judgement comes from `lib/roster.ts`, and `roster.test.ts` is its
// fence. This suite has no renderer, so a rule in JSX has no test.

import { useMemo, useState, type ReactNode } from "react";

import { creditsOf } from "@/lib/fleet";
import { formatDay, seatsTotals, statusHelp, type OrgRow } from "@/lib/format";
import { statusWords } from "@/lib/lifecycle";
import { daysLeftLabel, formatCr, formatInr, type CustomerMoney } from "@/lib/money";
import {
  attentionFlags,
  filterRoster,
  moneyNote,
  nextDate,
  nextSort,
  sortBy,
  sortRoster,
  type RosterFilter,
  type Sort,
  type SortKey,
} from "@/lib/roster";
import { lifecycleTone, type StatusTone } from "@/lib/tone";
import { runwayTone } from "@/lib/usage";
import { Chip, Filter } from "./ui/Form";
import { Bar } from "./ui/Layout";
import { Status, Toned } from "./ui/Status";
import { Cell, Name, Row, Table } from "./ui/Table";

/** Alerts lead, and a chip with nobody in it does not show. */
const FILTERS: { key: RosterFilter; label: string; always?: boolean }[] = [
  { key: "attention", label: "Alerts" },
  { key: "all", label: "All", always: true },
  { key: "active", label: "Active", always: true },
  { key: "trial", label: "Trial", always: true },
  { key: "suspended", label: "Suspended" },
  { key: "deleted", label: "Deleted" },
];

const COLS: { key: SortKey; label: string; num?: boolean; tip?: string }[] = [
  { key: "name", label: "Customer" },
  { key: "status", label: "Status" },
  { key: "alert", label: "Alert" },
  { key: "seats", label: "Seats", num: true, tip: "Used / bought" },
  { key: "credits", label: "Credits left", num: true },
  { key: "charged", label: "We charged, 30d", num: true, tip: "Seats with a payment on record, and bought credits used" },
  { key: "profit", label: "Profit, 30d", num: true, tip: "What we charged, less the AI cost" },
  { key: "renews", label: "Renews", num: true, tip: "Or the day the trial ends" },
];

const tone = (t: StatusTone) => (t === "danger" || t === "warn" ? t : null);

export default function CustomerTable({
  orgs,
  money,
  drawsSince,
  windowDays,
  add,
}: {
  orgs: OrgRow[];
  /** The money of each customer, by slug. A missing or null entry means that
   *  the usage read did not include them: not known, and never zero. */
  money: Record<string, CustomerMoney | null>;
  drawsSince: string | null;
  windowDays: number;
  /** The main button. */
  add: ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<RosterFilter>("all");
  const [sort, setSort] = useState<Sort | null>(null);
  // One `now` for each row, or two rows could disagree about "Ends today".
  const [now] = useState(() => new Date());

  const count = useMemo(
    () => (key: RosterFilter) => filterRoster(orgs, "", key, now).length,
    [orgs, now],
  );
  const chips = FILTERS.filter((f) => f.always || count(f.key) > 0);
  // A chip can lose its last customer after a write. All then takes its place.
  const filter = chips.some((c) => c.key === picked) ? picked : "all";
  const rows = useMemo(() => {
    const found = filterRoster(orgs, query, filter, now);
    return sort ? sortBy(found, money, sort, now) : sortRoster(found, now);
  }, [orgs, money, query, filter, sort, now]);
  const note = filter === "deleted" ? null : moneyNote(rows.map((o) => money[o.slug] ?? null), drawsSince, windowDays, now);

  return (
    <>
      <Bar>
        <Filter value={query} onChange={setQuery} label="Filter customers" />
        {chips.map((c) => (
          <Chip key={c.key} on={filter === c.key} count={count(c.key)} onClick={() => setPicked(c.key)}>
            {c.label}
          </Chip>
        ))}
        {add}
      </Bar>
      <Table
        label="Customers"
        cols={COLS.map((c) => ({
          label: c.label,
          num: c.num,
          tip: c.tip,
          sort: { dir: sort?.key === c.key ? sort.dir : null, onSort: () => setSort((s) => nextSort(s, c.key)) },
        }))}
        empty={rows.length > 0 ? null : orgs.length === 0 ? "No customers" : "No match"}
        foot={
          rows.length > 0 && (
            <>
              <span>
                {rows.length} / {count(filter)}
              </span>
              {note && <span>{note}</span>}
            </>
          )
        }
      >
        {rows.map((o) => (
          <CustomerRow key={o.slug} org={o} money={money[o.slug] ?? null} now={now} />
        ))}
      </Table>
    </>
  );
}

function CustomerRow({ org, money: m, now }: { org: OrgRow; money: CustomerMoney | null; now: Date }) {
  const href = `/customers/${encodeURIComponent(org.slug)}`;
  const flags = attentionFlags(org, now);
  const seats = seatsTotals(org.seats);
  // Null is "not known", and never 0.
  const left = creditsOf({ org, money: m });
  const days = m ? daysLeftLabel(m.daysLeft) : null;
  const next = nextDate(org);
  const profit = m?.profit.value ?? null;
  const estimate = m?.profit.estimated ? "Estimate" : undefined;
  return (
    <Row href={href}>
      <Cell tip={org.slug}>
        <Name href={href}>{org.name}</Name>
      </Cell>
      <Cell tip={statusHelp(org.status) || undefined}>
        <Status tone={org.status === "deleted" ? "off" : lifecycleTone(org.status)}>{statusWords(org)}</Status>
      </Cell>
      {/* The worst one shows, and the tip holds the rest. */}
      <Cell tip={flags.length > 1 ? flags.map((f) => f.label).join(". ") : undefined}>
        {flags[0] && (
          <Toned tone={tone(flags[0].tone) ?? "muted"}>
            {flags[0].label}
            {flags.length > 1 ? ` +${flags.length - 1}` : ""}
          </Toned>
        )}
      </Cell>
      <Cell num tone={seats?.oversubscribed ? "warn" : null}>
        {seats ? `${seats.assigned} / ${seats.purchased}` : "—"}
      </Cell>
      <Cell num tone={left !== null && left < 0 ? "danger" : m ? tone(runwayTone(m.daysLeft.days)) : null} tip={days ?? undefined}>
        {left === null ? "—" : formatCr(left)}
      </Cell>
      <Cell num muted={!m} tip={m ? (m.charged.estimated ? "Estimate" : undefined) : "Not known"}>
        {formatInr(m?.charged.value ?? null)}
      </Cell>
      <Cell num muted={!m} tone={profit !== null && profit < 0 ? "danger" : null} tip={m ? estimate : "Not known"}>
        {formatInr(profit)}
      </Cell>
      <Cell num tip={next.iso ? next.label : undefined}>
        {next.iso ? formatDay(next.iso, now) : "—"}
      </Cell>
    </Row>
  );
}
