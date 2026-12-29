"use client";

// The activity log: who did what, to which customer.
//
// 🔴 **The cursor lives only in this component's state.** Each fresh read starts
// at the newest row. A late commit can land behind a row that a person already
// read, so a scroll can miss it, and the next fresh read shows it. A cursor in
// the URL or in storage would turn that short miss into a permanent one.

import { useCallback, useEffect, useRef, useState } from "react";

import {
  SHARED_TOKEN,
  WHEN,
  activityQuery,
  actIcon,
  actorChoices,
  actorWords,
  datesCross,
  detailWords,
  emergencyKeyWarning,
  istTime,
  targetChoices,
  type ActivityRow,
  type When,
} from "@/lib/activity";
import { actionWords } from "@/lib/activityWords";
import { refusalText } from "@/lib/send";
import { KIND_WORDS } from "@/lib/stamp";
import { Button, IconButton } from "../ui/Button";
import { Bar, Did, Notice } from "../ui/Layout";
import { Status, Toned } from "../ui/Status";
import { Cell, Name, Row, Table } from "../ui/Table";
import s from "./team.module.css";

const COLS = [{ label: "Time (IST)" }, { label: "Person" }, { label: "Act" }, { label: "Customer" }, { label: "Detail" }];

export default function Activity({
  actions,
  staff,
  orgs,
  missing,
  named,
  start = "",
  names = {},
}: {
  /** Only the acts that happened, read from the log and not from a list. */
  actions: string[];
  staff: string[];
  orgs: { slug: string; name: string }[];
  /** The filters whose list did not load. */
  missing: string[];
  /** True when the reader signed in by name, and not with the shared key. */
  named: boolean;
  /** The target of the address, such as "tier:tier-fast": a stamp opened it. */
  start?: string;
  /** The name of a target, such as "Fast" for the tier "tier-fast". */
  names?: Record<string, string>;
}) {
  /** `null`: the first page did not arrive yet. Never show that as "none". */
  const [rows, setRows] = useState<ActivityRow[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [org, setOrg] = useState("");
  const [target, setTarget] = useState(start);
  const [when, setWhen] = useState<When>({ key: "", from: "", to: "" });
  /** The uses of the shared key. `null`: not read yet, so no line. */
  const [uses, setUses] = useState<number | null>(null);
  const turn = useRef(0);
  const crossed = datesCross(when);

  const load = useCallback(
    async (next: string | null) => {
      // Two quick filter changes can answer in the wrong order. Only the last
      // question may fill the table.
      const mine = ++turn.current;
      setBusy(true);
      setError(null);
      try {
        const res = await fetch(activityQuery({ actor, action, org, target, when }, next, new Date()));
        const raw = await res.text();
        if (mine !== turn.current) return;
        if (!res.ok) {
          setError(
            refusalText(res.status, raw) +
              (res.status === 500 ? " On a new Console, the log may not be set up." : ""),
          );
          return;
        }
        const body = JSON.parse(raw) as {
          activity: ActivityRow[];
          next_cursor: string | null;
          breakglass_uses_7d?: number | null;
        };
        setRows((had) => (next && had ? [...had, ...body.activity] : body.activity));
        setCursor(body.next_cursor);
        // Only the first page counts them.
        if (!next) setUses(body.breakglass_uses_7d ?? null);
      } catch {
        if (mine === turn.current) setError("The Console did not answer. Try again.");
      } finally {
        if (mine === turn.current) setBusy(false);
      }
    },
    [actor, action, org, target, when],
  );

  // A new filter starts at the newest row. The old rows and the old cursor
  // belong to another question, so they go.
  useEffect(() => {
    setRows(null);
    setCursor(null);
    if (crossed) {
      // An answer that is on its way belongs to the old dates.
      turn.current++;
      setBusy(false);
      setError(null);
      return;
    }
    void load(null);
  }, [load, crossed]);

  const now = new Date();
  const alarm = emergencyKeyWarning(named, uses);
  const things = targetChoices(rows ?? [], target, names);
  const kinds = Object.entries(KIND_WORDS).sort((a, b) => a[1].localeCompare(b[1]));
  const words = [...actions].sort((a, b) => actionWords(a).localeCompare(actionWords(b)));

  return (
    <>
      {alarm && <Notice tone="danger">{alarm}</Notice>}
      <Bar>
        <select className={s.pick} aria-label="Person" value={actor} onChange={(e) => setActor(e.target.value)}>
          <option value="">Everyone</option>
          {actorChoices(staff, rows ?? [], actor).map((a) => (
            <option key={a} value={a}>
              {actorWords(a)}
            </option>
          ))}
        </select>
        <select className={s.pick} aria-label="Act" value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">All acts</option>
          {words.map((a) => (
            <option key={a} value={a}>
              {actionWords(a)}
            </option>
          ))}
        </select>
        <select className={s.pick} aria-label="Customer" value={org} onChange={(e) => setOrg(e.target.value)}>
          <option value="">All customers</option>
          {orgs.map((o) => (
            <option key={o.slug} value={o.slug}>
              {o.name}
            </option>
          ))}
        </select>
        <select className={s.pick} aria-label="Target" value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">All targets</option>
          {things.length > 0 && (
            <optgroup label="One">
              {things.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </optgroup>
          )}
          <optgroup label="All of a kind">
            {kinds.map(([kind, name]) => (
              <option key={kind} value={kind}>
                {name}
              </option>
            ))}
          </optgroup>
        </select>
        <select
          className={s.pick}
          aria-label="Dates"
          value={when.key}
          onChange={(e) => setWhen({ key: e.target.value as When["key"], from: "", to: "" })}
        >
          {Object.entries(WHEN).map(([key, name]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </select>
        {when.key === "custom" &&
          (["from", "to"] as const).map((end) => (
            <input
              key={end}
              className={s.date}
              type="date"
              aria-label={end === "from" ? "First day" : "Last day"}
              data-tip={end === "from" ? "First day" : "Last day"}
              value={when[end]}
              onChange={(e) => setWhen({ ...when, [end]: e.target.value })}
            />
          ))}
        <IconButton icon="refresh" label="Newest" onClick={() => void load(null)} busy={busy} refused={crossed ? "The first day is after the last day" : null} />
        {missing.length > 0 && <Toned tone="warn">Filters not loaded: {missing.join(", ")}</Toned>}
      </Bar>
      {error && <Notice tone="danger">{error}</Notice>}
      {crossed && <Notice tone="warn">The first day is after the last day.</Notice>}
      <Table
        label="Activity"
        cols={COLS}
        empty={rows?.length ? null : error || crossed ? "Not loaded" : rows === null ? "Loading" : "No acts"}
      >
        {(rows ?? []).map((r) => (
          <Row key={r.id}>
            <Cell>{istTime(r.created_at, now)}</Cell>
            <Cell tip={r.actor === SHARED_TOKEN ? "One token for all. It passes each role" : undefined}>
              {r.actor === SHARED_TOKEN ? <Toned tone="warn">{actorWords(r.actor)}</Toned> : r.actor}
            </Cell>
            {/* 🔴 A refusal is the row that a person came to find, so it does
                not look like the others. The raw code stays on hover. */}
            <Cell tip={r.action}>
              {r.action === "refused" ? (
                <Status tone="danger">{actionWords(r.action, r.detail)}</Status>
              ) : (
                <Did icon={actIcon(r.action, r.detail)}>{actionWords(r.action, r.detail)}</Did>
              )}
            </Cell>
            <Cell>
              {/* No customer is normal: an act on our staff or on AI names none. */}
              {r.org_slug && (
                <Name href={`/customers/${encodeURIComponent(r.org_slug)}`}>{r.org_name ?? r.org_slug}</Name>
              )}
            </Cell>
            <Cell>
              <span className={s.detail}>{detailWords(r.action, r.detail, now)}</span>
            </Cell>
          </Row>
        ))}
      </Table>
      {cursor && rows !== null && (
        <div className={s.older}>
          <Button icon="down" disabled={busy} onClick={() => void load(cursor)}>
            Older
          </Button>
        </div>
      )}
    </>
  );
}
