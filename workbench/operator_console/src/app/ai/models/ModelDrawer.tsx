"use client";

// The facts of one model: what it reads, and what the vendor charges US. The
// price that a customer pays is on the tier, never here.
//
// ⚠️ `lib/modelForm.ts` owns the body. Blank is "not known" and never zero.

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { CatalogModel, FeedModel } from "@/lib/contract";
import { canFillFromFeed, driftFor } from "@/lib/feed";
import { type Box, type ModelDraft, type ModelErrors, modelBody, modelDraft, modelErrors, withFeed } from "@/lib/modelForm";
import { send } from "@/lib/send";
import { plain, shortModel } from "@/lib/tierTable";
import { wrapsMidnight } from "@/lib/window";
import { Button } from "../../ui/Button";
import { Drawer } from "../../ui/Drawer";
import { Field } from "../../ui/Form";
import { Toned } from "../../ui/Status";
import s from "../ai.module.css";

export default function ModelDrawer({ m, feedRow, onClose }: { m: CatalogModel; feedRow?: FeedModel; onClose: () => void }) {
  const router = useRouter();
  const [was] = useState(() => modelDraft(m));
  const [d, setD] = useState<ModelDraft>(was);
  const [errors, setErrors] = useState<ModelErrors>({});
  const [refused, setRefused] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const dirty = (Object.keys(d) as (keyof ModelDraft)[]).some((k) => d[k] !== was[k]);
  const drift = driftFor(m, feedRow);
  const set = (next: Partial<ModelDraft>) => {
    if (busy) return;
    setD({ ...d, ...next });
    setErrors({});
    setRefused(null);
  };
  const box = (k: Box | "offStart" | "offEnd", label: string, placeholder?: string) => (
    <Field
      label={label}
      inputMode={k === "offStart" || k === "offEnd" ? undefined : "decimal"}
      autoComplete="off"
      placeholder={placeholder}
      value={d[k]}
      error={errors[k]}
      onChange={(e) => set({ [k]: e.target.value })}
    />
  );
  // The boxes of the job, and each other one that holds a number.
  const units = (
    [
      ["minute", "Minute, $", "transcribe"],
      ["character", "Character, $", "speak"],
      ["image", "Image, $", "image"],
    ] as const
  ).filter(([k, , kind]) => m.kinds.includes(kind) || was[k] !== "" || d[k] !== "");

  async function save() {
    if (busy) return;
    const bad = modelErrors(d);
    if (Object.keys(bad).length > 0) return setErrors(bad);
    setBusy(true);
    const r = await send("/api/operator/catalog/profiles", "POST", modelBody(m.id, d));
    setBusy(false);
    if (!r.ok) return setRefused(r.error);
    router.refresh();
    onClose();
  }

  return (
    <Drawer
      title={shortModel(m.id)}
      sub={m.id}
      dirty={dirty}
      busy={busy}
      onClose={onClose}
      foot={
        <Button kind="main" icon="confirm" disabled={busy || !dirty} title={dirty ? undefined : "Nothing changed"} onClick={() => void save()}>
          Save
        </Button>
      }
    >
      {refused && (
        <p className={s.error} role="alert">
          {refused}
        </p>
      )}
      <fieldset className={s.form} disabled={busy}>
        <section className={s.part}>
          <div className={s.head}>
            <h2>We pay, $ / 1M tokens</h2>
            {/* It fills the boxes and nothing more. A person saves. */}
            {canFillFromFeed(feedRow) && (
              <Button icon="refresh" onClick={() => set(withFeed(d, feedRow as FeedModel))}>
                Vendor price
              </Button>
            )}
          </div>
          {drift.length > 0 && (
            <Toned tone="warn">Vendor now: {drift.map((x) => `$${plain(x.upstream)} ${x.label}`).join(", ")}</Toned>
          )}
          <div className={s.fields}>
            {box("in", "In", "Not known")}
            {box("out", "Out", "Not known")}
            {box("cached", "Cached in", "Not known")}
            {units.map(([k, label]) => (
              <div key={k}>{box(k, label, "Not known")}</div>
            ))}
          </div>
          <details className={s.more} open={Boolean(was.offStart || was.inOff || was.outOff || was.cachedOff) || undefined}>
            <summary>Cheaper hours</summary>
            <div className={s.fields}>
              {box("offStart", "Start, UTC", "16:30")}
              {box("offEnd", "End, UTC", "00:30")}
              <span className={s.quiet}>{wrapsMidnight(d.offStart, d.offEnd) && "Ends the next day"}</span>
              {box("inOff", "In")}
              {box("outOff", "Out")}
              {box("cachedOff", "Cached in")}
            </div>
          </details>
          <details className={s.more} open={Boolean(was.longFrom || was.inLong || was.outLong || was.cachedLong) || undefined}>
            <summary>Long text</summary>
            <div className={s.fields}>
              {box("longFrom", "Above, tokens", "272000")}
              <span />
              <span />
              {box("inLong", "In")}
              {box("outLong", "Out")}
              {box("cachedLong", "Cached in")}
            </div>
          </details>
        </section>
        <section className={s.part}>
          <h2>Facts</h2>
          <Field label="Name" value={d.label} placeholder={shortModel(m.id)} onChange={(e) => set({ label: e.target.value })} />
          <Field label="Good at" value={d.description} placeholder="Cheap and quick" onChange={(e) => set({ description: e.target.value })} />
          <div className={`${s.fields} ${s.two}`}>
            {box("context", "Reads, tokens", "200000")}
            {box("maxOut", "Writes, tokens", "64000")}
          </div>
          <div className={s.states}>
            <label className={s.check}>
              <input type="checkbox" checked={d.images} onChange={(e) => set({ images: e.target.checked })} />
              Reads images
            </label>
            <label className={s.check}>
              <input type="checkbox" checked={d.thinks} onChange={(e) => set({ thinks: e.target.checked })} />
              Thinks first
            </label>
          </div>
        </section>
      </fieldset>
    </Drawer>
  );
}
