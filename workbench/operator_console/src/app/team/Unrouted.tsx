"use client";

// The sign-ins that found no customer (task 711). Only the newest five show at
// first, because the log below is what most people came for.
//
// ⚠️ Not each box proves the address before it asks, so no word here may say
// that it is verified. A new customer passes here too, before the company
// exists. The Console hides that person when the company is there.

import { useState } from "react";

import { istTime } from "@/lib/activity";
import type { UnroutedSignins } from "@/lib/unrouted";
import { Button } from "../ui/Button";
import { Card } from "../ui/Layout";
import { Cell, Row, Table } from "../ui/Table";
import s from "./team.module.css";

const FIRST = 5;
const COLS = [{ label: "Address" }, { label: "Box" }, { label: "Last try (IST)" }, { label: "Tries", num: true }];

export default function Unrouted({ read }: { read: UnroutedSignins }) {
  const [all, setAll] = useState(false);
  const rows = all ? read.signins : read.signins.slice(0, FIRST);
  const more = read.signins.length - rows.length;
  const now = new Date();
  return (
    <div className={s.unrouted}>
      <Card title="Sign-ins with no customer" end={!read.recording ? "Recording is off" : read.truncated ? "Only the newest 200" : "Kept 14 days"} flush>
        <Table label="Sign-ins with no customer" cols={COLS} empty={rows.length > 0 ? null : "None recorded"} flush>
          {rows.map((r) => (
            <Row key={`${r.box} ${r.email}`}>
              <Cell>{r.email}</Cell>
              <Cell>{r.box}</Cell>
              <Cell tip={`First try ${istTime(r.first_seen_at, now)}`}>{istTime(r.last_seen_at, now)}</Cell>
              <Cell num>{r.attempts}</Cell>
            </Row>
          ))}
        </Table>
      </Card>
      {more > 0 && (
        <div className={s.older}>
          <Button icon="down" onClick={() => setAll(true)}>
            {`Show ${more} more`}
          </Button>
        </div>
      )}
    </div>
  );
}
