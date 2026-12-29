"use client";

// One tier: its models in order, what we pay, what we charge, the margin, the
// goal, and a test. One Save for all of it.
//
// 🔴 `lib/tierSave.ts` owns the writes, their order and the words of a half
// save. A tier that runs on a new model at the old price is real money, so the
// drawer never says "saved" for one part of two.
//
// ⚠️ The state is judged on the DRAFT. A person who adds a second model of the
// same vendor must read that before they save it, and not after.

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { AiCatalog, TierJob } from "@/lib/contract";
import { backupOptions, chainProblems, orderedChain } from "@/lib/fallback";
import { dayText } from "@/lib/modelTable";
import { costBasis, defaultMarginPct, inrLabel, marginPct, parseMarginPct, savedAssumptions } from "@/lib/priceboard";
import { marginLabelPct } from "@/lib/pricing";
import { type TierPriceRow, legMargins, plannedMargin, suggestFor } from "@/lib/priceRows";
import { identityLabel } from "@/lib/providers";
import { capableModelsFor } from "@/lib/readiness";
import { send } from "@/lib/send";
import { type FieldErrors, type Mode, type TierDraft, draftErrors, dropsPrice, draftOf, landed, priceFields, runPlan, savePlan, stopsEarning } from "@/lib/tierSave";
import { type DeadVendors, type TierRow, chainNodes, chainStates, legsText, payOf, payText, shortModel, shortUnit } from "@/lib/tierTable";
import { Acts, Button, IconButton } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Drawer } from "../ui/Drawer";
import { Field, SelectField } from "../ui/Form";
import { Pairs } from "../ui/Layout";
import { Stamp } from "../ui/Stamp";
import { Status, Toned } from "../ui/Status";
import { TryIt, canTry } from "./Try";
import s from "./ai.module.css";

const BASIS = { measured: "measured", mixed: "part estimated", estimated: "estimated", none: "" } as const;

export default function TierDrawer({
  row,
  catalog,
  armed,
  dead,
  onClose,
}: {
  row: TierRow;
  catalog: AiCatalog;
  armed: string[];
  dead: DeadVendors;
  onClose: () => void;
}) {
  const router = useRouter();
  const { tier, job, price } = row;
  const [was, setWas] = useState<TierDraft>(() => draftOf(orderedChain(job).map((x) => x.model), price));
  const [d, setD] = useState<TierDraft>(was);
  const [adding, setAdding] = useState(false);
  const [trying, setTrying] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [said, setSaid] = useState<{ errors: FieldErrors; refused: string | null }>({ errors: {}, refused: null });

  const set = (next: Partial<TierDraft>) => {
    // The writes that run now hold the old draft.
    if (busy) return;
    setD({ ...d, ...next });
    setSaid({ errors: {}, refused: null });
  };

  const ctx = { models: catalog.models, armed, dead };
  const shown: TierJob = { ...job, chain: d.chain.map((model, i) => ({ model, rank: i + 1 })) };
  const nodes = chainNodes(shown, ctx);
  const states = d.chain.length > 0 ? chainStates(chainProblems(shown, ctx)) : [];
  const steps = savePlan(tier.slug, job.task, d, was, price);
  const dirty = steps.length > 0;

  function move(from: number, to: number) {
    const chain = [...d.chain];
    const [m] = chain.splice(from, 1);
    chain.splice(to, 0, m);
    set({ chain });
  }

  function save() {
    if (busy) return;
    // Refused here, before the first write, so a blank price never leaves the
    // new models saved and the price not.
    const errors = draftErrors(d, was, price);
    if (Object.keys(errors).length > 0) return setSaid({ errors, refused: null });
    // 🔴 One select and one press must not make a paid tier free.
    if (stopsEarning(steps, was)) return setConfirm(true);
    void write();
  }

  async function write(): Promise<string | null> {
    setBusy(true);
    const out = await runPlan(steps, send);
    setBusy(false);
    if (out.saved.length > 0) {
      setWas(landed(was, d, out.saved));
      router.refresh();
    }
    if (out.error === null) onClose();
    else setSaid({ errors: {}, refused: out.error });
    return out.error;
  }

  return (
    <>
      <Drawer
        title={row.name}
        sub={tier.registered && !tier.customerVisible ? "Customers do not pick it" : undefined}
        dirty={dirty}
        busy={busy}
        onClose={onClose}
        foot={
          <>
            {canTry(tier.slug) && (
              <span className={s.start} data-tip={dirty ? "Save first" : was.chain.length === 0 ? "No model" : undefined}>
                <Button icon="test" disabled={dirty || was.chain.length === 0} onClick={() => setTrying(true)}>
                  Test
                </Button>
              </span>
            )}
            <Button kind="main" icon="confirm" disabled={busy || !dirty} title={dirty ? undefined : "Nothing changed"} onClick={save}>
              Save
            </Button>
          </>
        }
      >
        {said.refused && (
          <p className={s.error} role="alert">
            {said.refused}
          </p>
        )}
        <fieldset className={s.form} disabled={busy}>
          <section className={s.part}>
            <h2>Models</h2>
            {d.chain.length > 0 && (
              <ol className={s.steps}>
                {d.chain.map((m, i) => (
                  <li key={`${i}-${m}`} className={nodes[i].bad ? `${s.step} ${s.stepBad}` : s.step}>
                    <span>{i + 1}</span>
                    <a className={s.model} href={`/ai/models?q=${encodeURIComponent(m)}`} data-tip={m}>
                      {shortModel(m)}
                    </a>
                    {nodes[i].bad && <Toned tone="danger">{nodes[i].bad}</Toned>}
                    <Acts>
                      <IconButton icon="up" label={`Up, ${shortModel(m)}`} refused={i === 0 ? "It is first." : null} onClick={() => move(i, i - 1)} />
                      <IconButton
                        icon="down"
                        label={`Down, ${shortModel(m)}`}
                        refused={i === d.chain.length - 1 ? "It is last." : null}
                        onClick={() => move(i, i + 1)}
                      />
                      <IconButton icon="delete" danger label={`Remove ${shortModel(m)}`} onClick={() => set({ chain: d.chain.filter((_, j) => j !== i) })} />
                    </Acts>
                  </li>
                ))}
              </ol>
            )}
            {adding ? (
              <AddModel
                catalog={catalog}
                task={job.task}
                chain={d.chain}
                onPick={(m) => {
                  set({ chain: [...d.chain, m] });
                  setAdding(false);
                }}
              />
            ) : (
              <div className={s.wide}>
                <Button icon="add" onClick={() => setAdding(true)}>
                  Model
                </Button>
              </div>
            )}
            {d.chain.length === 0 && was.chain.length > 0 && <Toned tone="warn">Save turns this tier off.{dropsPrice(d, was, price) && " The new price is not saved."}</Toned>}
            {states.length > 0 && (
              <div className={s.states}>
                {states.map((x) => (
                  <span key={x.word} data-tip={x.tip}>
                    <Status tone={x.tone}>{x.word}</Status>
                  </span>
                ))}
              </div>
            )}
          </section>

          {price && d.chain.length > 0 && <Price paid={was.mode === "priced"} row={price} catalog={catalog} d={d} set={set} errors={said.errors} />}
          {price && <Goal row={price} d={d} set={set} errors={said.errors} />}
          <Backups catalog={catalog} tier={tier.slug} task={job.task} />
        </fieldset>
      </Drawer>
      {confirm && (
        <Dialog
          title={d.mode === "absorbed" ? "Make free?" : d.mode === "priced" ? "Price at zero?" : "Remove price?"}
          target={row.name}
          line="Customers pay nothing for this tier."
          act={{ label: d.mode === "absorbed" ? "Make free" : d.mode === "priced" ? "Price at zero" : "Remove price", icon: "confirm", danger: true, run: write }}
          onClose={() => setConfirm(false)}
        />
      )}
      {trying && <TryIt tier={tier.slug} name={row.name} onClose={() => setTrying(false)} />}
    </>
  );
}

/** The models that can do this job, by vendor. A vendor that the chain does
 *  not use comes first, because only that one is a real backup. */
function AddModel({ catalog, task, chain, onPick }: { catalog: AiCatalog; task: string; chain: string[]; onPick: (m: string) => void }) {
  const can = capableModelsFor(
    catalog.models.flatMap((m) => m.kinds.map((kind) => ({ model: m.id, task: kind }))),
    task,
  ).filter((m) => !chain.includes(m));
  const byId = new Map(catalog.models.map((m) => [m.id, m]));
  const unit = catalog.tasks.find((t) => t.slug === task)?.natural_unit ?? "tokens";
  if (can.length === 0) {
    return (
      <Button icon="add" href="/ai/models">
        New model
      </Button>
    );
  }
  return (
    <SelectField label={chain.length === 0 ? "First model" : "Backup"} value="" autoFocus onChange={(e) => e.target.value && onPick(e.target.value)}>
      <option value="">Choose</option>
      {backupOptions(can, catalog.models, chain).map((g) => (
        <optgroup key={g.provider} label={g.alreadyInChain ? `${identityLabel(g.provider)}, in use` : identityLabel(g.provider)}>
          {g.options.map((o) => (
            <option key={o.model} value={o.model}>
              {shortModel(o.model)}, {payText(byId.get(o.model) ?? null, task, unit, catalog.creditPrice) ?? "price unknown"}
            </option>
          ))}
        </optgroup>
      ))}
    </SelectField>
  );
}

const LABEL = { input: "In", output: "Out", cached: "Cached in", perUnit: "Price" } as const;
const TIP = {
  input: "What the customer sends",
  output: "What the AI writes",
  cached: "Text that the vendor has already. Most of a chat is this.",
  perUnit: undefined,
} as const;

function Price({ paid, row, catalog, d, set, errors }: { paid: boolean; row: TierPriceRow; catalog: AiCatalog; d: TierDraft; set: (n: Partial<TierDraft>) => void; errors: FieldErrors }) {
  const credit = catalog.creditPrice;
  const a = savedAssumptions(credit);
  // The row as it is AFTER this save, so the margin moves while a person types.
  const next: TierPriceRow = {
    ...row,
    primaryId: d.chain[0],
    primary: catalog.models.find((m) => m.id === d.chain[0]) ?? null,
    rate: {
      tier: row.tier.slug,
      task: row.task,
      unit: row.unit,
      mode: d.mode,
      inputPer1m: d.input,
      outputPer1m: d.output,
      cachedInputPer1m: d.cached,
      creditsPerUnit: d.perUnit,
    },
  };
  const goal = d.keep.trim() || defaultMarginPct(catalog);
  const fill = suggestFor(next, a, parseMarginPct(goal));
  const pay = payOf(next, credit);
  const legs = legMargins(next, a);
  const planned = plannedMargin(next, a);
  return (
    <section className={s.part}>
      <div className={s.head}>
        <h2>Price / {row.tokenPriced ? "1M tokens" : shortUnit(row.unit)}</h2>
        {d.mode === "priced" && fill && (
          <Button onClick={() => set(row.tokenPriced ? { input: fill.input, output: fill.output, cached: fill.cached } : { perUnit: fill.input })}>
            Fill for {goal}%
          </Button>
        )}
      </div>
      <Pairs
        items={[
          ["We pay", <span key="p" data-tip={pay.tip}>{pay.tone ? <Toned tone={pay.tone}>{pay.text}</Toned> : pay.text}</span>],
        ]}
      />
      <SelectField label="Charge" value={d.mode} onChange={(e) => set({ mode: e.target.value as Mode })}>
        <option value="priced">Paid</option>
        <option value="absorbed">Free on purpose</option>
        <option value="unpriced">No price</option>
      </SelectField>
      {paid && d.mode !== "priced" && <Toned tone="danger">Customers pay nothing for this tier.</Toned>}
      {d.mode === "priced" && (
        <>
          <div className={row.tokenPriced ? s.fields : `${s.fields} ${s.two}`}>
            {priceFields(row.tokenPriced).map((k) => (
              <div key={k} data-tip={TIP[k]}>
                <Field
                  label={`${LABEL[k]}, credits`}
                  inputMode="decimal"
                  autoComplete="off"
                  value={d[k]}
                  onChange={(e) => set({ [k]: e.target.value })}
                  error={errors[k] ?? (k === "cached" && d.input.trim() && !d.cached.trim() ? "Blank is not zero" : null)}
                  hint={d[k].trim() ? (inrLabel(d[k].trim(), credit) ?? undefined) : undefined}
                />
              </div>
            ))}
          </div>
          <Pairs
            items={[
              [
                "Margin",
                legs ? (
                  Object.values(legs).some((x) => x !== null && x < 0) ? (
                    <Toned key="m" tone="danger">
                      {legsText(legs)}
                    </Toned>
                  ) : (
                    legsText(legs)
                  )
                ) : planned === null ? (
                  <Toned key="m" tone="muted">
                    Unknown
                  </Toned>
                ) : (
                  marginLabelPct(planned)
                ),
              ],
            ]}
          />
        </>
      )}
      <Stamp kind="tier_rate" id={`${row.tier.slug}/${row.task}`} />
    </section>
  );
}

/** What we aim to keep, and the limit that alarms. Neither one changes a bill:
 *  the first fills a price, and the second is judged on calls that ran. */
function Goal({ row, d, set, errors }: { row: TierPriceRow; d: TierDraft; set: (n: Partial<TierDraft>) => void; errors: FieldErrors }) {
  const m = row.margin;
  const earned = m?.realisedMargin ?? null;
  const under = earned !== null && m?.marginFloor != null && Number(earned) < Number(m.marginFloor);
  const basis = m ? BASIS[costBasis(m)] : "";
  return (
    <section className={s.part}>
      <h2 data-tip="It changes no bill">Profit goal</h2>
      <div className={`${s.fields} ${s.two}`}>
        <Field label="Keep, %" inputMode="numeric" value={d.keep} onChange={(e) => set({ keep: e.target.value })} error={errors.keep} placeholder="None" />
        <Field label="Warn below, %" inputMode="numeric" value={d.floor} onChange={(e) => set({ floor: e.target.value })} error={errors.floor} placeholder="Never" />
      </div>
      <Pairs
        items={[
          [
            "7 days",
            earned === null ? (
              <Toned key="e" tone="muted">
                {m && m.calls > 0 ? "Cost not known" : "No calls"}
              </Toned>
            ) : (
              <span key="e">
                {under ? <Toned tone="danger">{marginPct(earned)}</Toned> : marginPct(earned)} kept{basis && `, ${basis}`}
              </span>
            ),
          ],
        ]}
      />
    </section>
  );
}

/** The days on which a backup answered. Each one is a call that the first
 *  model did not serve. */
function Backups({ catalog, tier, task }: { catalog: AiCatalog; tier: string; task: string }) {
  const rows = catalog.failovers.filter((f) => f.tier === tier && f.task === task);
  if (rows.length === 0) return null;
  return (
    <section className={s.part}>
      <h2>Backup answered, 14 days</h2>
      <ul className={s.list}>
        {rows.map((f) => (
          <li key={`${f.day}/${f.model}/${f.rank}`}>
            <span>{dayText(f.day)}</span>
            <span data-tip={`Number ${f.rank} in the order`}>{shortModel(f.model)}</span>
            <span>
              {f.requests} {f.requests === 1 ? "call" : "calls"}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
