// The Calls tab: which tier and which vendor model served each call (task 156).
//
// 🔴 No person and no text of the customer is on this page. The Console does not
// send them.

import { Button } from "../../ui/Button";
import { CountsFrom } from "../../ui/CountsFrom";
import { Bar, Card, Notice, Stack } from "../../ui/Layout";
import { Period } from "../../ui/Period";
import { Cell, Name, Row, Table } from "../../ui/Table";
import { callsHref, modelWords, NOT_RECORDED, shareWords, tierWords, type CallFilter, type Calls, type CallTotal } from "@/lib/calls";
import { formatCredits, formatUsd } from "@/lib/format";
import type { UsageRange } from "@/lib/range";
import CallList from "./CallList";
import type { Got } from "./load";

export default function CallsTab({
  slug,
  got,
  range,
  filter,
  now,
  countsFrom = null,
}: {
  slug: string;
  got: Got<Calls>;
  range: UsageRange;
  filter: CallFilter;
  now: Date;
  /** The start date of this customer (OPC-8), so a cut count says so. */
  countsFrom?: string | null;
}) {
  const { tier, model, cursor } = filter;
  const keep: Record<string, string> = { tab: "calls", ...(tier && { tier }), ...(model && { model }) };
  const path = `/customers/${encodeURIComponent(slug)}`;
  const shown = got.value;
  return (
    <>
      <Bar>
        <Period path={path} range={range} keep={keep} />
        <CountsFrom orgs={[{ counts_from: countsFrom }]} path={path} range={range} now={now} keep={keep} />
        {tier && (
          <Button icon="close" href={callsHref(slug, range, { model })}>
            {tierWords(tier)}
          </Button>
        )}
        {model && (
          <Button icon="close" href={callsHref(slug, range, { tier })}>
            {modelWords(model)}
          </Button>
        )}
      </Bar>
      {shown === null ? (
        <Notice tone="warn">The calls did not load. {got.error}</Notice>
      ) : (
        <Stack>
          {shown.tiers && (
            <Totals title="Calls per tier" name="Tier" rows={shown.tiers} words={tierWords} href={(key) => callsHref(slug, range, { tier: key, model })} />
          )}
          {shown.models && (
            <Totals title="Calls per vendor model" name="Vendor model" rows={shown.models} words={modelWords} href={(key) => callsHref(slug, range, { tier, model: key })} />
          )}
          <Card title="Each call" flush>
            <CallList
              calls={shown.calls}
              now={now.toISOString()}
              foot={
                (cursor || shown.nextCursor) && (
                  <>
                    {cursor && <Button href={callsHref(slug, range, { tier, model })}>Newest</Button>}
                    {shown.nextCursor && <Button href={callsHref(slug, range, { tier, model, cursor: shown.nextCursor })}>Older</Button>}
                  </>
                )
              }
            />
          </Card>
        </Stack>
      )}
    </>
  );
}

function Totals({
  title,
  name,
  rows,
  words,
  href,
}: {
  title: string;
  name: string;
  rows: CallTotal[];
  words: (key: string | null) => string;
  href: (key: string) => string;
}) {
  const all = rows.reduce((n, r) => n + r.calls, 0);
  return (
    <Card title={title} flush>
      <Table
        flush
        label={title}
        cols={[
          { label: name },
          { label: "Calls", num: true },
          { label: "Share", num: true },
          { label: "Credits", num: true },
          { label: "Our cost", num: true },
        ]}
        empty={rows.length === 0 ? "None" : null}
      >
        {rows.map((r) => (
          <Row key={r.key ?? NOT_RECORDED} href={r.key ? href(r.key) : undefined}>
            <Cell muted={!r.key}>{r.key ? <Name href={href(r.key)}>{words(r.key)}</Name> : words(null)}</Cell>
            <Cell num>{r.calls.toLocaleString("en-IN")}</Cell>
            <Cell num>{shareWords(r.calls, all)}</Cell>
            <Cell num>{formatCredits(r.credits)}</Cell>
            <Cell num>{formatUsd(r.costUsd)}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}
