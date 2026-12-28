"use client";

// Each customer's money for the period. A client component for the sort and
// for the deleted customers only: every figure arrives finished.

import { useState } from "react";

import {
  creditsOf,
  daysCell,
  estimateLine,
  marginCell,
  nextSort,
  rowTips,
  sortFleet,
  type Fact,
  type FleetKey,
  type FleetRow,
  type FleetSort,
} from "@/lib/fleet";
import { formatCr, formatInr, type Price } from "@/lib/money";
import { Chip } from "../ui/Form";
import { Toned } from "../ui/Status";
import { Cell, GroupRow, Name, Row, Table, type Column } from "../ui/Table";
import s from "./money.module.css";

const HEADS: { by: FleetKey; label: string; tip?: string }[] = [
  { by: "name", label: "Customer" },
  { by: "charged", label: "We charged", tip: "Seats and bought credits used" },
  { by: "aiCost", label: "AI cost", tip: "What the AI vendors billed us" },
  { by: "profit", label: "Profit", tip: "We charged minus AI cost" },
  { by: "margin", label: "Margin", tip: "Profit as a share of We charged" },
  { by: "credits", label: "Credits left" },
  { by: "days", label: "Days left", tip: "At the use of the last 7 days" },
];

function FigureCells({ row, price }: { row: FleetRow; price: Price | null }) {
  const m = row.money;
  const credits = creditsOf(row);
  const left = (tip?: string) => (
    <Cell num tone={credits !== null && credits < 0 ? "danger" : null} tip={tip}>
      {credits === null ? "—" : formatCr(credits)}
    </Cell>
  );
  if (!m) {
    // 🔴 Unknown and not zero. The usage read stops at a page limit, so this
    // can be the biggest customer that we have not loaded.
    return (
      <>
        <Cell num muted tip="Outside the usage read. Open the customer">
          Not known
        </Cell>
        <Cell num muted>—</Cell>
        <Cell num muted>—</Cell>
        <Cell num muted>—</Cell>
        {left()}
        <Cell num muted>—</Cell>
      </>
    );
  }
  const tips = rowTips(m, price);
  const days = daysCell(m);
  return (
    <>
      <Cell num tip={tips.charged}>{formatInr(m.charged.value)}</Cell>
      <Cell num tip={tips.aiCost}>{formatInr(m.aiCost.value)}</Cell>
      <Cell num tone={(m.profit.value ?? 0) < 0 ? "danger" : null} tip={tips.profit}>
        {formatInr(m.profit.value)}
      </Cell>
      <Cell num tip={tips.margin}>{marginCell(row)}</Cell>
      {left(tips.credits)}
      <Cell num muted={days.muted} tone={days.tone} tip={days.tip}>
        {days.text}
      </Cell>
    </>
  );
}

export default function ByCustomer({
  rows,
  deleted,
  marks,
  price,
}: {
  rows: FleetRow[];
  /** 🔴 Deleted customers. They are in no total, so they show apart. */
  deleted: FleetRow[];
  /** What to know about a customer, by slug. */
  marks: Record<string, Fact[]>;
  price: Price | null;
}) {
  const [sort, setSort] = useState<FleetSort>({ by: "charged", dir: "desc" });
  const [open, setOpen] = useState(false);

  const cols: Column[] = HEADS.map((h) => ({
    label: h.label,
    tip: h.tip,
    num: h.by !== "name",
    sort: { dir: sort.by === h.by ? sort.dir : null, onSort: () => setSort((now) => nextSort(now, h.by)) },
  }));
  const draw = (row: FleetRow) => {
    const href = `/customers/${encodeURIComponent(row.org.slug)}`;
    return (
      <Row key={row.org.slug} href={href}>
        <Cell>
          <Name href={href}>{row.org.name}</Name>
          <span className={s.marks}>
            {(marks[row.org.slug] ?? []).map((f) => (
              <span key={f.key} data-tip={f.tip}>
                <Toned tone={f.tone}>{f.text}</Toned>
              </span>
            ))}
          </span>
        </Cell>
        <FigureCells row={row} price={price} />
      </Row>
    );
  };
  const estimate = estimateLine(rows);

  return (
    <Table
      label="Money by customer"
      cols={cols}
      empty={rows.length + (open ? deleted.length : 0) === 0 ? "No customers" : null}
      foot={
        (estimate || deleted.length > 0) && (
          <>
            {estimate && <span className={s.foot}>{estimate}</span>}
            {deleted.length > 0 && (
              <Chip on={open} count={deleted.length} onClick={() => setOpen((v) => !v)}>
                Deleted
              </Chip>
            )}
          </>
        )
      }
    >
      {sortFleet(rows, sort).map(draw)}
      {open && deleted.length > 0 && (
        <>
          <GroupRow span={cols.length}>Deleted, not in the totals</GroupRow>
          {sortFleet(deleted, sort).map(draw)}
        </>
      )}
    </Table>
  );
}
