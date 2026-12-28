"use client";

// Pick customers, preview, then start. The real run needs a preview of the same
// form: an edit takes the preview away, and the button with it.

import { useState } from "react";

import { post, refusalOf, succeeded } from "@/lib/answer";
import {
  finishedWords,
  resultWords,
  startBlocked,
  startBody,
  startCells,
  willChange,
  type StartAnswer,
  type StartForm,
} from "@/lib/cleanStart";
import { statusWords } from "@/lib/lifecycle";
import { formatCr } from "@/lib/money";
import { todayIst } from "@/lib/range";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field, SelectField } from "../ui/Form";
import { Bar, Card, Notice, PageHead, Stack } from "../ui/Layout";
import { Toned } from "../ui/Status";
import { Cell, Name, Row, Table } from "../ui/Table";
import s from "../customers.module.css";

type Org = { slug: string; name: string; status: string; balance: string };

const DAY = 86_400_000;
const DEFAULT_DAYS = 30;

export default function CleanStart({ orgs }: { orgs: Org[] }) {
  const [now] = useState(() => new Date());
  const today = todayIst(now);
  const tomorrow = todayIst(new Date(now.getTime() + DAY));
  const [form, setForm] = useState<StartForm>({
    slugs: [],
    ends: todayIst(new Date(now.getTime() + DEFAULT_DAYS * DAY)),
    from: today,
    credits: "5000",
    reason: "",
    suspended: false,
    paid: false,
  });
  const [answer, setAnswer] = useState<StartAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);

  const change = (part: Partial<StartForm>) => {
    setForm((f) => ({ ...f, ...part }));
    setAnswer(null);
    setError(null);
  };
  const picked = new Set(form.slugs);
  const toggle = (slug: string) =>
    change({ slugs: picked.has(slug) ? form.slugs.filter((x) => x !== slug) : [...form.slugs, slug] });
  const every = orgs.length > 0 && orgs.every((o) => picked.has(o.slug));

  const blocked = startBlocked(form, today);
  const rows = new Map((answer?.rows ?? []).map((r) => [r.slug, r]));
  const count = answer?.dry_run ? willChange(answer.rows) : 0;

  /** Send the form. The words of a refusal, or null. */
  async function run(dryRun: boolean): Promise<string | null> {
    const a = await post("/api/operator/clean-start", startBody(form, dryRun));
    if (!succeeded(a)) return refusalOf(a);
    setAnswer(JSON.parse(a.text) as StartAnswer);
    return null;
  }

  async function preview() {
    setBusy(true);
    setError(await run(true));
    setBusy(false);
  }

  return (
    <Stack>
      <PageHead title="Clean start" />
      <Card>
        <div className={s.startForm}>
          <Field label="Trial ends" type="date" min={tomorrow} value={form.ends} onChange={(e) => change({ ends: e.target.value })} />
          <SelectField label="Count from" value={form.from} onChange={(e) => change({ from: e.target.value })}>
            <option value={today}>Today</option>
            <option value={tomorrow}>Tomorrow</option>
          </SelectField>
          <Field label="Credits" inputMode="numeric" value={form.credits} onChange={(e) => change({ credits: e.target.value })} />
          <Field label="Reason" value={form.reason} maxLength={500} onChange={(e) => change({ reason: e.target.value })} />
        </div>
        <div className={s.startTicks}>
          <label>
            <input type="checkbox" checked={form.suspended} onChange={(e) => change({ suspended: e.target.checked })} />
            Suspended customers too
          </label>
          <label>
            <input type="checkbox" checked={form.paid} onChange={(e) => change({ paid: e.target.checked })} />
            Customers that paid online too
          </label>
        </div>
      </Card>
      {error && <Notice tone="danger">{error}</Notice>}
      {answer && !answer.dry_run && (
        <Notice tone={finishedWords(answer.rows).tone}>{finishedWords(answer.rows).text}</Notice>
      )}
      <Bar>
        <Button onClick={() => void preview()} disabled={busy || Boolean(blocked)}>
          Preview
        </Button>
        {blocked && <Toned tone="muted">{blocked}</Toned>}
        {count > 0 && (
          <Button kind="danger" end onClick={() => setAsking(true)}>
            {`Start ${count}`}
          </Button>
        )}
      </Bar>
      <Table
        label="Customers"
        cols={[
          { label: "Customer" },
          { label: "Status" },
          { label: "Credits", num: true },
          { label: "Trial ends", num: true },
          { label: "Paid until", num: true, tip: "The paid period that closes" },
          { label: "Result" },
        ]}
        empty={orgs.length ? null : "No customers"}
        foot={
          orgs.length > 0 && (
            <label className={s.startAll}>
              <input
                type="checkbox"
                checked={every}
                onChange={() => change({ slugs: every ? [] : orgs.map((o) => o.slug) })}
              />
              {`All. ${picked.size} / ${orgs.length} picked`}
            </label>
          )
        }
      >
        {orgs.map((o) => {
          const r = rows.get(o.slug);
          const c = r ? startCells(r, now) : null;
          const said = r ? resultWords(r) : null;
          return (
            <Row key={o.slug}>
              <Cell>
                <label className={s.startAll}>
                  <input type="checkbox" checked={picked.has(o.slug)} onChange={() => toggle(o.slug)} />
                  <Name>{o.name}</Name>
                </label>
              </Cell>
              <Cell>{c?.status ?? statusWords(o)}</Cell>
              <Cell num>{c?.credits ?? formatCr(Number(o.balance))}</Cell>
              <Cell num>{c?.ends ?? ""}</Cell>
              <Cell num>{c?.paid ?? ""}</Cell>
              <Cell>{said && <Toned tone={said.tone}>{said.text}</Toned>}</Cell>
            </Row>
          );
        })}
      </Table>
      {asking && (
        <Dialog
          title="Clean start?"
          target={count === 1 ? "1 customer" : `${count} customers`}
          line="Ends paid plans and sets the credits. No undo."
          typed="clean start"
          act={{
            label: "Start",
            danger: true,
            run: () => run(false),
          }}
          onClose={() => setAsking(false)}
        />
      )}
    </Stack>
  );
}
