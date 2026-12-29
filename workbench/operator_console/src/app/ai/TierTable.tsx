"use client";

// Every tier in one table: its models in order, what we pay, what we charge,
// the margin and one state. A row opens the drawer that changes it.
//
// ⚠️ No rule is here. `lib/tierTable.ts` says what each cell holds.

import { useMemo, useState } from "react";

import type { AiCatalog } from "@/lib/contract";
import { type DeadVendors, type Money, needsLook, tierRows } from "@/lib/tierTable";
import { IconButton } from "../ui/Button";
import { Chain } from "../ui/Chain";
import { Chip } from "../ui/Form";
import { Bar } from "../ui/Layout";
import { Stamp } from "../ui/Stamp";
import { Status, Toned } from "../ui/Status";
import { Cell, GroupRow, Name, Row, Table } from "../ui/Table";
import TierDrawer from "./TierDrawer";
import s from "./ai.module.css";

const COLS = [
  { label: "Tier" },
  { label: "Models" },
  { label: "We pay", num: true },
  { label: "We charge", num: true },
  { label: "Margin", num: true, tip: "Our share of the price, if all goes to the first model" },
  { label: "State" },
  { label: "Changed by", tip: "The models and the profit goal. The price has its own" },
];

/** More than this many unknown tiers stay behind one button. A test box had
 *  105 of them, and they hid the ten that a customer can buy. */
const LOOSE = 5;

export default function TierTable({
  catalog,
  armed,
  dead,
  start,
  empty = "No tiers",
}: {
  catalog: AiCatalog;
  /** The vendors that can answer now. */
  armed: string[];
  /** The vendors that refuse each call, and why. */
  dead: DeadVendors;
  /** The tier to open at once, from the address. */
  start?: string;
  empty?: string;
}) {
  const groups = useMemo(() => tierRows(catalog, armed, dead), [catalog, armed, dead]);
  const all = groups.flatMap((g) => g.rows);
  const [alerts, setAlerts] = useState(false);
  const [loose, setLoose] = useState(false);
  const [open, setOpen] = useState<string | null>(
    () => (start && all.find((r) => r.tier.slug === start && (!r.tier.task || r.job.task === r.tier.task))?.key) || null,
  );
  const row = all.find((r) => r.key === open);
  const count = all.filter(needsLook).length;

  function close() {
    setOpen(null);
    // A refresh of the page must not open the drawer again.
    if (start) window.history.replaceState(null, "", "/ai");
  }

  return (
    <>
      <Bar>
        <Chip on={!alerts} count={all.length} onClick={() => setAlerts(false)}>
          All
        </Chip>
        <Chip on={alerts} count={count} onClick={() => setAlerts(true)}>
          Alerts
        </Chip>
        <span className={s.quiet}>Per 1M tokens, in / out</span>
      </Bar>
      <Table label="Tiers" cols={COLS} empty={all.length === 0 ? empty : alerts && count === 0 ? "No alerts" : null}>
        {groups.map((g) => {
          const rows = alerts ? g.rows.filter(needsLook) : g.rows;
          if (rows.length === 0) return null;
          const folds = g.group === "Not registered" && rows.length > LOOSE;
          return [
            <GroupRow key={g.group} span={COLS.length}>
              {folds ? `${g.group}, ${rows.length}` : g.group}
              {folds && (
                <IconButton icon={loose ? "up" : "down"} label={loose ? "Hide" : "Show"} onClick={() => setLoose(!loose)} />
              )}
            </GroupRow>,
            ...(folds && !loose ? [] : rows).map((r) => (
              <Row key={r.key} onOpen={() => setOpen(r.key)}>
                <Cell>
                  <Name onClick={() => setOpen(r.key)}>{r.name}</Name>
                </Cell>
                <Cell>
                  <Chain nodes={r.nodes} />
                </Cell>
                <MoneyCell m={r.pay} />
                <MoneyCell m={r.charge} />
                <MoneyCell m={r.margin} />
                <Cell tip={r.states.map((x) => (r.states.length > 1 ? `${x.word}: ${x.tip}` : x.tip)).join(" ")}>
                  <Status tone={r.states[0].tone}>{r.states[0].word}</Status>
                </Cell>
                <Cell>
                  <Stamp kind="tier" id={r.tier.slug} short />
                </Cell>
              </Row>
            )),
          ];
        })}
      </Table>
      {row && <TierDrawer key={row.key} row={row} catalog={catalog} armed={armed} dead={dead} onClose={close} />}
    </>
  );
}

/** One amount. Its tip holds the parts that the column leaves out. */
export function MoneyCell({ m }: { m: Money }) {
  return (
    <Cell num tip={m.tip}>
      {m.tone ? <Toned tone={m.tone}>{m.text}</Toned> : m.text}
    </Cell>
  );
}
