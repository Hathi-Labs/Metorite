"use client";

// Add models of one vendor: from the vendor's price list, or by id.
//
// ⚠️ Two writes for each model, one at a time, in `lib/modelForm.ts`. The words
// say what landed, and the ones that failed stay ticked for a second try.

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { type AiCatalog, KIND_LABEL, type FeedModel, type ProviderAccount } from "@/lib/contract";
import { availableByVendor, feedPriceLabel, selectableIds, toggleAll, togglePick } from "@/lib/feed";
import { STREAMS, VERB_LABEL, type Verb, usualVerb, verbsForTask } from "@/lib/invocation";
import { addFromFeed } from "@/lib/modelForm";
import { formatTokens, retirementOf } from "@/lib/modelSearch";
import { identityLabel } from "@/lib/providers";
import { vendorWarning } from "@/lib/readiness";
import { send } from "@/lib/send";
import { shortModel } from "@/lib/tierTable";
import { Button } from "../../ui/Button";
import { Drawer } from "../../ui/Drawer";
import { Field, Filter, SelectField } from "../../ui/Form";
import { Toned } from "../../ui/Status";
import s from "../ai.module.css";

/** Rows before the "more" button. One vendor can offer 500. */
const CAP = 12;

const jobOf = (f: FeedModel) => (f.task && f.task in KIND_LABEL ? KIND_LABEL[f.task as keyof typeof KIND_LABEL] : f.mode);

export default function AddModels({
  vendor,
  catalog,
  accounts,
  accountsKnown,
  identity,
  onClose,
}: {
  vendor: string;
  catalog: AiCatalog;
  accounts: ProviderAccount[];
  accountsKnown: boolean;
  identity: string[];
  onClose: () => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [more, setMore] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);

  const offered = useMemo(() => availableByVendor(catalog.feed, "").get(vendor) ?? [], [catalog.feed, vendor]);
  const rows = availableByVendor(catalog.feed, query).get(vendor) ?? [];
  const drawn = more ? rows : rows.slice(0, CAP);
  // Only the rows on screen. A tick never takes a model that nobody saw.
  const ids = selectableIds(drawn);
  const today = new Date();

  async function add() {
    if (busy) return;
    setBusy(true);
    setSaid(null);
    let done = 0;
    const again: string[] = [];
    const problems: string[] = [];
    for (const f of offered.filter((x) => picked.has(x.id))) {
      const r = await addFromFeed(f, send);
      if (r.added) done += 1;
      // 🔴 A model that landed with no price leaves this list. A second try
      // would find nothing and close as if all was well.
      else again.push(f.id);
      if (r.problem) problems.push(r.problem);
    }
    setBusy(false);
    // Also after a part of them: a model that landed must leave this list.
    router.refresh();
    if (problems.length === 0) return onClose();
    setPicked(new Set(again));
    setSaid(`${done} added, ${again.length} not. ${problems.slice(0, 3).join(" ")}`);
  }

  return (
    <Drawer
      title="Add models"
      sub={identityLabel(vendor)}
      dirty={picked.size > 0}
      busy={busy}
      onClose={onClose}
      foot={
        <Button kind="main" icon="add" disabled={busy || picked.size === 0} title={picked.size === 0 ? "Pick a model" : undefined} onClick={() => void add()}>
          Add{picked.size > 0 && ` ${picked.size}`}
        </Button>
      }
    >
      {said && (
        <p className={s.error} role="alert">
          {said}
        </p>
      )}
      <fieldset className={s.form} disabled={busy}>
        {offered.length > 0 && (
          <section className={s.part}>
            <div className={s.head}>
              <Filter value={query} onChange={setQuery} label={`Filter ${identityLabel(vendor)} models`} />
              <Button disabled={busy || ids.length === 0} title={ids.length === 0 ? "No model to pick" : undefined} onClick={() => setPicked(toggleAll(picked, ids))}>
                {ids.length > 0 && ids.every((id) => picked.has(id)) ? "None" : "All"}
              </Button>
            </div>
            <ul className={s.pick}>
              {drawn.map((f) => {
                const price = feedPriceLabel(f);
                const end = retirementOf(f.deprecatedOn, today);
                return (
                  <li key={f.id}>
                    <label>
                      <input
                        type="checkbox"
                        disabled={busy || !f.task}
                        checked={picked.has(f.id)}
                        onChange={() => setPicked((p) => togglePick(p, f.id))}
                      />
                      <span className={s.model}>{shortModel(f.id)}</span>
                      <span>{price ?? <Toned tone="warn">No price</Toned>}</span>
                      <small>
                        {jobOf(f)}
                        {f.contextWindow !== null && `, ${formatTokens(f.contextWindow)}`}
                        {!f.task && ", not usable yet"}
                        {end && `, ${end.label}`}
                      </small>
                    </label>
                  </li>
                );
              })}
            </ul>
            {rows.length === 0 && <span className={s.quiet}>No match</span>}
            {rows.length > drawn.length && (
              <div className={s.wide}>
                <Button onClick={() => setMore(true)}>{rows.length - drawn.length} more</Button>
              </div>
            )}
          </section>
        )}
        <ById vendor={vendor} catalog={catalog} accounts={accounts} accountsKnown={accountsKnown} identity={identity} busy={busy} setBusy={setBusy} onDone={() => picked.size === 0 && onClose()} />
      </fieldset>
    </Drawer>
  );
}

/** A model that the price list does not have. */
function ById({
  vendor,
  catalog,
  accounts,
  accountsKnown,
  identity,
  busy,
  setBusy,
  onDone,
}: {
  vendor: string;
  catalog: AiCatalog;
  accounts: ProviderAccount[];
  accountsKnown: boolean;
  identity: string[];
  /** One write at a time in the whole panel. */
  busy: boolean;
  setBusy: (on: boolean) => void;
  onDone: () => void;
}) {
  const router = useRouter();
  const first = catalog.tasks[0]?.slug ?? "chat";
  const [id, setId] = useState(`${vendor}/`);
  const [task, setTask] = useState(first);
  const [verb, setVerb] = useState<Verb>(() => usualVerb(first, `${vendor}/`));
  const [streams, setStreams] = useState(STREAMS.includes(first));
  const [refused, setRefused] = useState<string | null>(null);
  const [landed, setLanded] = useState<string | null>(null);

  // 🔴 The verb follows the job AND the vendor in the id, so one vendor's key
  // never goes to the host of another (CP-13h).
  function change(nextId: string, nextTask: string) {
    if (busy) return;
    setId(nextId);
    setTask(nextTask);
    setVerb(usualVerb(nextTask, nextId));
    setStreams(STREAMS.includes(nextTask));
    setRefused(null);
    setLanded(null);
  }

  async function add() {
    if (busy) return;
    setBusy(true);
    setRefused(null);
    const r = await send("/api/operator/catalog/capabilities", "POST", { model: id.trim(), task, invocation: verb, streams });
    setBusy(false);
    if (!r.ok) return setRefused(r.error);
    router.refresh();
    // With models still ticked above, the panel stays, and this box is empty.
    change(`${vendor}/`, task);
    setLanded(`${id.trim()} added.`);
    onDone();
  }

  const typed = id.trim() !== `${vendor}/` && id.trim() !== "";
  // A key read that failed proves nothing, so it warns of nothing.
  const warning = typed && accountsKnown ? vendorWarning(id, accounts, identity) : null;
  return (
    <section className={s.part}>
      <h2>By id</h2>
      <Field label="Model id" value={id} autoComplete="off" spellCheck={false} onChange={(e) => change(e.target.value, task)} />
      {warning && <Toned tone="warn">{warning}</Toned>}
      <div className={`${s.fields} ${s.two}`}>
        <SelectField label="Job" value={task} onChange={(e) => change(id, e.target.value)}>
          {catalog.tasks.map((t) => (
            <option key={t.slug} value={t.slug}>
              {t.label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Call type" value={verb} onChange={(e) => setVerb(e.target.value as Verb)}>
          {verbsForTask(task, id).map((v) => (
            <option key={v} value={v}>
              {VERB_LABEL[v]}
            </option>
          ))}
        </SelectField>
      </div>
      {STREAMS.includes(task) && (
        <label className={s.check}>
          <input type="checkbox" checked={streams} onChange={(e) => setStreams(e.target.checked)} />
          Streams
        </label>
      )}
      {landed && <span role="status"><Toned tone="ok">{landed}</Toned></span>}
      {refused && (
        <p className={s.error} role="alert">
          {refused}
        </p>
      )}
      <div>
        <Button icon="add" disabled={busy || !typed} title={typed ? undefined : "Type the id"} onClick={() => void add()}>
          Add by id
        </Button>
      </div>
    </section>
  );
}
