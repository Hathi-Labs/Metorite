"use client";

// The single calls. A press on a row opens what we know of that call.

import { useState, type ReactNode } from "react";

import { Drawer } from "../../ui/Drawer";
import { Pairs } from "../../ui/Layout";
import { Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { backupWords, callFacts, modelWords, tierWords, type Call } from "@/lib/calls";
import { formatCredits, formatUsd, formatWhen } from "@/lib/format";
import { moduleWords } from "@/lib/peopleUse";

export default function CallList({ calls, now, foot }: { calls: Call[]; now: string; foot?: ReactNode }) {
  const [open, setOpen] = useState<Call | null>(null);
  const at = new Date(now);
  return (
    <>
      <Table
        flush
        label="Each call"
        cols={[
          { label: "Time", tip: "In India" },
          { label: "Tier" },
          { label: "Vendor model", tip: "The model that served the call" },
          { label: "App" },
          { label: "Credits", num: true },
          { label: "Our cost", num: true },
        ]}
        empty={calls.length === 0 ? "None" : null}
        foot={foot}
      >
        {calls.map((c) => {
          const backup = backupWords(c.rank);
          return (
            <Row key={c.id} onOpen={() => setOpen(c)}>
              <Cell>
                <Name onClick={() => setOpen(c)}>{formatWhen(c.at, at)}</Name>
              </Cell>
              <Cell muted={!c.tier}>{tierWords(c.tier)}</Cell>
              <Cell muted={!c.model}>
                {modelWords(c.model)} {backup && <Toned tone="warn">{backup}</Toned>}
              </Cell>
              <Cell muted={!c.module}>{moduleWords(c.module)}</Cell>
              <Cell num>{formatCredits(c.credits)}</Cell>
              <Cell num muted={c.costUsd === null}>
                {formatUsd(c.costUsd)}
              </Cell>
            </Row>
          );
        })}
      </Table>
      {open && (
        <Drawer title="Model call" sub={formatWhen(open.at, at)} onClose={() => setOpen(null)}>
          <Pairs items={callFacts(open)} />
        </Drawer>
      )}
    </>
  );
}
