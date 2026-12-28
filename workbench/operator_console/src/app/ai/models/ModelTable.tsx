"use client";

// Every vendor, and under it every model that we can use from it.
//
// ⚠️ No rule is here. `lib/modelTable.ts` says what each cell holds. And this
// file reads nothing by itself: the page reads the lists on the server with
// the token of the person, so no list is on a path that a browser can replay.

import { useRouter } from "next/navigation";
import { Fragment, useMemo, useState } from "react";

import type { AiCatalog, CatalogModel, ProviderAccount, VendorFeed, VendorHealth } from "@/lib/contract";
import { blindButFillable, feedById } from "@/lib/feed";
import { tierHref } from "@/lib/golive";
import { fillPrices } from "@/lib/modelForm";
import { type SortKey, formatTokens } from "@/lib/modelSearch";
import { type ModelRow, type VendorRow, alertsIn, dayText, filterVendors, jobText, priceAge, vendorRows } from "@/lib/modelTable";
import { identityLabel } from "@/lib/providers";
import { REASON_MAX, typedReason } from "@/lib/reason";
import { send } from "@/lib/send";
import { shortModel } from "@/lib/tierTable";
import { Acts, Button, IconButton } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Chip, Field, Filter } from "../../ui/Form";
import { Bar, Notice } from "../../ui/Layout";
import { Stamp } from "../../ui/Stamp";
import { Status, Toned } from "../../ui/Status";
import { Cell, GroupRow, Name, Row, Table } from "../../ui/Table";
import { MoneyCell } from "../TierTable";
import s from "../ai.module.css";
import AddModels from "./AddModels";
import ModelDrawer from "./ModelDrawer";
import VendorKey from "./VendorKey";

type Open =
  | { what: "model"; m: CatalogModel }
  | { what: "remove"; m: CatalogModel }
  | { what: "add"; vendor: string }
  | { what: "key"; vendor: string | null }
  | { what: "drop"; key: ProviderAccount };

export default function ModelTable({
  catalog,
  accounts,
  accountsKnown,
  identity,
  health,
  armed,
  feed,
  start,
  now,
}: {
  catalog: AiCatalog;
  accounts: ProviderAccount[];
  /** False when the key read failed. The table then claims no missing key. */
  accountsKnown: boolean;
  /** Vendors that sign with the platform's identity, so they need no key. */
  identity: string[];
  health: VendorHealth[];
  armed: string[];
  feed: VendorFeed;
  start: string;
  /** One clock for the whole table, from the server. */
  now: string;
}) {
  const router = useRouter();
  const [query, setQuery] = useState(start);
  const [alerts, setAlerts] = useState(false);
  const [sort, setSort] = useState<SortKey | null>(null);
  const [open, setOpen] = useState<Open | null>(null);
  const [busy, setBusy] = useState<"prices" | "balance" | "fill" | null>(null);
  const [said, setSaid] = useState<{ tone: "danger" | "warn" | "ok"; text: string } | null>(null);

  const today = useMemo(() => new Date(now), [now]);
  const view = useMemo(() => vendorRows(catalog, accounts, health, armed, identity, today), [catalog, accounts, health, armed, identity, today]);
  const shown = filterVendors(view.shown, query, alerts, sort);
  const byId = useMemo(() => feedById(feed), [feed]);
  const blind = useMemo(() => blindButFillable(catalog.models, feed, armed), [catalog.models, feed, armed]);
  const age = priceAge(feed, today);

  /** One act of the page: it says a refusal word for word, and it reloads the
   *  rows in place, so the filter and the scroll stay. */
  async function act(what: "prices" | "balance", path: string) {
    setBusy(what);
    setSaid(null);
    const r = await send(path, "POST");
    setBusy(null);
    if (!r.ok) setSaid({ tone: "danger", text: r.error });
    else router.refresh();
  }
  const refreshPrices = () => act("prices", "/api/operator/catalog/feed");
  const checkBalance = () => act("balance", "/api/operator/providers/health/check");

  async function fill() {
    setBusy("fill");
    setSaid(null);
    const rows = blind.flatMap((m) => byId.get(m.id) ?? []);
    const out = await fillPrices(rows, send);
    setBusy(null);
    // The rows that landed leave the list even when another one failed.
    router.refresh();
    if (out.failed.length > 0) {
      setSaid({ tone: "danger", text: `${out.done} filled, ${out.failed.length} not. ${out.failed.slice(0, 3).join(" ")}` });
    }
  }

  const by = (key: SortKey) => ({
    dir: sort === key ? (key === "context" ? ("desc" as const) : ("asc" as const)) : null,
    onSort: () => setSort(sort === key ? null : key),
  });
  const cols = [
    { label: "Model", sort: by("name") },
    { label: "Job" },
    { label: "Context", num: true, tip: "How much it reads at once, in tokens", sort: by("context") },
    { label: "We pay", num: true, sort: by("cheapest") },
    { label: "Used by" },
    { label: "Changed by" },
    { label: "Acts", quiet: true },
  ];

  const close = () => setOpen(null);

  return (
    <>
      <Bar>
        <Filter value={query} onChange={setQuery} label="Filter models" />
        <Chip on={!alerts} count={view.shown.reduce((n, v) => n + v.models.length, 0)} onClick={() => setAlerts(false)}>
          All
        </Chip>
        <Chip on={alerts} count={alertsIn(view.shown)} onClick={() => setAlerts(true)}>
          Alerts
        </Chip>
        <span className={s.quiet}>Per 1M tokens, in / out</span>
        <span className={s.barEnd}>
          <span className={s.quiet} data-tip={age.tip}>
            {age.tone ? <Toned tone={age.tone}>{age.text}</Toned> : age.text}
          </span>
          <IconButton framed icon="refresh" label="Refresh prices" busy={busy !== null} onClick={() => void refreshPrices()} />
          {blind.length > 0 && (
            <Button disabled={busy !== null} onClick={() => void fill()}>
              Fill {blind.length} {blind.length === 1 ? "price" : "prices"}
            </Button>
          )}
          <Button kind="main" icon="add" onClick={() => setOpen({ what: "key", vendor: null })}>
            Vendor
          </Button>
        </span>
      </Bar>
      {said && <Notice tone={said.tone}>{said.text}</Notice>}
      <Table label="Models by vendor" cols={cols} empty={view.shown.length === 0 ? "No vendors" : shown.length === 0 ? "No match" : null}>
        {shown.map((v) => (
          <Fragment key={v.provider}>
            <GroupRow span={cols.length} big id={`vendor-${v.provider}`}>
              <VendorLine
                v={v}
                known={accountsKnown}
                busy={busy !== null}
                onAdd={() => setOpen({ what: "add", vendor: v.provider })}
                onKey={() => setOpen({ what: "key", vendor: v.provider })}
                onDrop={(key) => setOpen({ what: "drop", key })}
                onCheck={() => void checkBalance()}
              />
            </GroupRow>
            {v.own.map((k) => (
              <Row key={k.id} child>
                <Cell muted>{k.orgSlug}</Cell>
                <Cell muted>Own key</Cell>
                <Cell />
                <Cell />
                <Cell muted>{k.createdAt && `Since ${dayText(k.createdAt)}`}</Cell>
                <Cell />
                <Cell num>
                  <IconButton icon="delete" danger label={`Remove key ${k.orgSlug}`} onClick={() => setOpen({ what: "drop", key: k })} />
                </Cell>
              </Row>
            ))}
            {v.models.map((r) => (
              <ModelLine key={r.m.id} r={r} onOpen={() => setOpen({ what: "model", m: r.m })} onRemove={() => setOpen({ what: "remove", m: r.m })} />
            ))}
          </Fragment>
        ))}
      </Table>
      {open?.what === "model" && <ModelDrawer m={open.m} feedRow={byId.get(open.m.id)} onClose={close} />}
      {open?.what === "remove" && <RemoveModel m={open.m} onClose={close} />}
      {open?.what === "add" && (
        <AddModels vendor={open.vendor} catalog={catalog} accounts={accounts} accountsKnown={accountsKnown} identity={identity} onClose={close} />
      )}
      {open?.what === "key" && <VendorKey vendor={open.vendor} rest={view.rest} accounts={accounts} onClose={close} />}
      {open?.what === "drop" && <RemoveKey k={open.key} onClose={close} />}
    </>
  );
}

/** A vendor: its state, its balance, and the acts on its key. */
function VendorLine({
  v,
  known,
  busy,
  onAdd,
  onKey,
  onDrop,
  onCheck,
}: {
  v: VendorRow;
  known: boolean;
  busy: boolean;
  onAdd: () => void;
  onKey: () => void;
  onDrop: (k: ProviderAccount) => void;
  onCheck: () => void;
}) {
  const key = v.platform;
  const where = key && [key.label, key.apiBase, key.createdAt && `since ${dayText(key.createdAt)}`].filter(Boolean).join(", ");
  return (
    <div className={s.vendor}>
      <strong data-tip={where || undefined}>{v.name}</strong>
      <span data-tip={known ? v.state.tip : "The keys did not load."}>
        <Status tone={known ? v.state.tone : "neutral"}>{known ? v.state.word : "Not known"}</Status>
      </span>
      {v.facts.map((f) => (
        <span key={f.text} data-tip={f.tip} className={f.tone ? undefined : s.quiet}>
          {f.tone ? <Toned tone={f.tone}>{f.text}</Toned> : f.text}
        </span>
      ))}
      {/* A vendor with no key and no record of one has nobody to name. */}
      <Stamp kind="provider_key" id={v.provider} quiet={!key} />
      <Acts>
        {(key || v.identity) && <IconButton icon="refresh" label="Check balances" busy={busy} onClick={onCheck} />}
        <IconButton icon="add" label={`Add models ${v.name}`} onClick={onAdd} />
        {/* A vendor with no key to install has no key acts. */}
        {(key || !v.identity) && <IconButton icon="key" label={key ? `Replace key ${v.name}` : `Add key ${v.name}`} onClick={onKey} />}
        {key && <IconButton icon="delete" danger label={`Remove key ${v.name}`} onClick={() => onDrop(key)} />}
      </Acts>
    </div>
  );
}

function ModelLine({ r, onOpen, onRemove }: { r: ModelRow; onOpen: () => void; onRemove: () => void }) {
  const { m, uses } = r;
  const name = shortModel(m.id);
  const label = m.label !== m.id && m.label !== name ? m.label : null;
  return (
    <Row child onOpen={onOpen}>
      <Cell mono tip={[label, m.description, m.id].filter(Boolean).join(". ")}>
        <Name onClick={onOpen}>{name}</Name>
      </Cell>
      <Cell>
        {m.declared && m.kinds.length > 0 ? jobText(m.kinds) : <Toned tone="warn">Not added</Toned>}
        {r.retires && (
          <span className={s.after} data-tip={r.retires.tip}>
            <Status tone={r.retires.tone}>{r.retires.word}</Status>
          </span>
        )}
      </Cell>
      <Cell num>{m.contextWindow === null ? "" : formatTokens(m.contextWindow)}</Cell>
      <MoneyCell m={r.pay} />
      <Cell>
        <span className={s.uses}>
          {uses.length === 0 ? (
            <Toned tone="muted">None</Toned>
          ) : (
            uses.map((u, i) => (
              <Fragment key={u.slug}>
                {i > 0 && ", "}
                <a href={tierHref(u.slug)} data-tip={u.rank === 1 ? "First model" : `Backup ${u.rank - 1}`}>
                  {u.name}
                </a>
              </Fragment>
            ))
          )}
        </span>
      </Cell>
      <Cell>
        <Stamp kind="model" id={m.id} short />
      </Cell>
      <Cell num>
        <Acts>
          <IconButton icon="edit" label={`Edit ${name}`} onClick={onOpen} />
          {/* The Console refuses it too. Here the words say which tier. */}
          <IconButton
            icon="delete"
            danger
            label={`Remove ${name}`}
            refused={uses.length > 0 ? `Used by ${uses.map((u) => u.name).join(", ")}.` : null}
            onClick={onRemove}
          />
        </Acts>
      </Cell>
    </Row>
  );
}

function RemoveModel({ m, onClose }: { m: CatalogModel; onClose: () => void }) {
  const router = useRouter();
  return (
    <Dialog
      title="Remove model?"
      target={shortModel(m.id)}
      line="No tier can use it. Its price stays saved."
      act={{
        label: "Remove",
        icon: "delete",
        danger: true,
        run: async () => {
          const r = await send("/api/operator/catalog/capabilities", "DELETE", { model: m.id });
          if (!r.ok) return r.error;
          router.refresh();
          return null;
        },
      }}
      onClose={onClose}
    />
  );
}

/** 🔴 The shared key serves each customer that has none of its own. */
function RemoveKey({ k, onClose }: { k: ProviderAccount; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const router = useRouter();
  return (
    <Dialog
      title="Remove key?"
      target={k.orgSlug ? `${identityLabel(k.provider)}, ${k.orgSlug}` : identityLabel(k.provider)}
      line={k.orgSlug ? "This customer then uses our key." : "AI through this vendor stops for customers."}
      act={{
        label: "Remove",
        icon: "delete",
        danger: true,
        run: async () => {
          const r = await send("/api/operator/providers/revoke", "POST", { provider: k.provider, org_slug: k.orgSlug, ...typedReason(reason) });
          if (!r.ok) return r.error;
          router.refresh();
          return null;
        },
      }}
      onClose={onClose}
    >
      <Field label="Reason" hint="Optional. The log keeps it." maxLength={REASON_MAX} value={reason} onChange={(e) => setReason(e.target.value)} />
    </Dialog>
  );
}
