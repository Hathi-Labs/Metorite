"use client";

// The pencil on the Seats fact: how many seats the customer holds. A seat for a
// PERSON is on the People tab. The Console writes the difference to the audit
// log, and it asks for the reason.

import { useRouter } from "next/navigation";
import { useState } from "react";

import { countBlocked, countBody, type CountForm } from "@/lib/customerForms";
import type { SeatRow } from "@/lib/format";
import type { CountPlan } from "@/lib/seatTiers";
import { send } from "@/lib/send";
import { IconButton } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Field, SelectField } from "../../ui/Form";
import { Notice } from "../../ui/Layout";

/** 🔴 The plan that each customer has. A price list that does not load must not
 *  take the act away. */
const BASE = "core";

type Props = {
  slug: string;
  seats: SeatRow[];
  /** The catalog, and each tier that it does not sell yet. */
  plans: CountPlan[];
  plansError: string | null;
};

export default function SeatCount(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <IconButton icon="edit" label="Change the seats" onClick={() => setOpen(true)} />
      {open && <CountDialog {...props} onClose={() => setOpen(false)} />}
    </>
  );
}

function CountDialog({ slug, seats, plans, plansError, onClose }: Props & { onClose: () => void }) {
  const router = useRouter();
  const line = (plan: string) => seats.find((s) => s.plan_slug === plan);
  const start = (plan: string): CountForm => ({ plan, count: String(line(plan)?.purchased ?? ""), reason: "" });
  const [form, setForm] = useState<CountForm>(() => start(plans[0]?.slug ?? BASE));
  const now = line(form.plan);
  return (
    <Dialog
      title="Change the seats"
      target={slug}
      // A tier that is not on sale can get seats too, for a pilot.
      line="This records no payment."
      act={{
        label: "Save",
        icon: "confirm",
        blocked: countBlocked(form, seats),
        run: async () => {
          const r = await send("/api/operator/seats/count", "POST", countBody(slug, form));
          if (!r.ok) return r.error;
          router.refresh();
          return null;
        },
      }}
      onClose={onClose}
    >
      {plansError && <Notice tone="warn">{plans.length === 0 ? `${plansError} This sets the ${BASE} plan.` : plansError}</Notice>}
      {plans.length > 1 && (
        <SelectField label="Plan" value={form.plan} onChange={(e) => setForm((f) => ({ ...start(e.target.value), reason: f.reason }))}>
          {plans.map((p) => (
            <option key={p.slug} value={p.slug}>
              {p.label}
            </option>
          ))}
        </SelectField>
      )}
      <Field
        label="Seats"
        inputMode="numeric"
        value={form.count}
        hint={now ? `${now.assigned} in use` : "None now"}
        onChange={(e) => setForm((f) => ({ ...f, count: e.target.value }))}
      />
      <Field
        label="Reason"
        value={form.reason}
        hint="The log keeps it."
        onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))}
      />
    </Dialog>
  );
}
