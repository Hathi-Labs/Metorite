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
          { label: "Hour", tip: "In India. Not the exact time" },
          { label: "Credits", num: true },
          { label: "Tier and vendor model", tip: "The model that served the call" },
          { label: "App" },
          { label: "Our cost", num: true },
        ]}
        empty={calls.length === 0 ? "None" : null}
        foot={foot}
      >
        {calls.map((c) => {
          const backup = backupWords(c);
          return (
            <Row key={c.id} onOpen={() => setOpen(c)}>
              <Cell>
                <Name onClick={() => setOpen(c)}>{formatWhen(c.hour, at)}</Name>
              </Cell>
              <Cell num>{formatCredits(c.credits)}</Cell>
              <Cell muted={!c.tier}>
                {tierWords(c.tier)} {backup && <Toned tone="warn">{backup}</Toned>}
                {c.tier || c.model ? (
                  <>
                    <br />
                    <Toned tone="muted">{modelWords(c.model)}</Toned>
                  </>
                ) : null}
              </Cell>
              <Cell muted={!c.module}>{moduleWords(c.module)}</Cell>
              <Cell num muted={c.costUsd === null}>
                {formatUsd(c.costUsd)}
              </Cell>
            </Row>
          );
        })}
      </Table>
      {open && (
        <Drawer title="Model call" sub={`Hour of ${formatWhen(open.hour, at)}`} onClose={() => setOpen(null)}>
          <Pairs items={callFacts(open)} />
        </Drawer>
      )}
    </>
  );
}
