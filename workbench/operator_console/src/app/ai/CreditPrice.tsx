"use client";

// The price of one credit, at the end of the tabs, with its pencil.
//
// 🔴 One number that every rupee on this page comes from, and the number that
// turns a bank transfer into credits. Each save is a new row, so the history
// stays. Setting it is a commercial act of the owner (H-42).

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { CreditPrice as Price } from "@/lib/contract";
import { dayText } from "@/lib/modelTable";
import { parseAssumption } from "@/lib/pricing";
import { send } from "@/lib/send";
import { IconButton } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Form";
import { Stamp } from "../ui/Stamp";
import { Toned } from "../ui/Status";
import s from "./ai.module.css";

/** "1.000000" is "1". The zeros of the column are not on the screen. */
const trim = (v: string): string => (v.includes(".") ? v.replace(/0+$/, "").replace(/\.$/, "") : v);

export default function CreditPrice({ price, open: start = false }: { price: Price | null; open?: boolean }) {
  const router = useRouter();
  const [open, setOpen] = useState(start);
  const [inr, setInr] = useState(price ? trim(price.inrPerCredit) : "");
  const [fx, setFx] = useState(price ? trim(price.usdToInr) : "");

  // Both or neither. One of the two converts nothing, and zero is no price.
  const blocked = parseAssumption(inr) === null || parseAssumption(fx) === null ? "Enter both" : null;

  async function save(): Promise<string | null> {
    const r = await send("/api/operator/catalog/credit-price", "POST", {
      inr_per_credit: inr.trim(),
      usd_to_inr: fx.trim(),
    });
    if (!r.ok) return r.error;
    router.refresh();
    return null;
  }

  function show() {
    setInr(price ? trim(price.inrPerCredit) : "");
    setFx(price ? trim(price.usdToInr) : "");
    setOpen(true);
  }

  return (
    <>
      {price ? (
        <span className={s.credit}>
          <span data-tip={price.effectiveFrom ? `Since ${dayText(price.effectiveFrom)}` : undefined}>
            1 credit = ₹{trim(price.inrPerCredit)}
          </span>
          <span data-tip="Our planning rate, not a live rate">$1 = ₹{trim(price.usdToInr)}</span>
          <Stamp kind="credit_price" id="global" />
        </span>
      ) : (
        <Toned tone="danger">No credit price</Toned>
      )}
      <IconButton icon="edit" label="Edit credit price" onClick={show} />
      {open && (
        <Dialog
          title="Credit price"
          line="Every rupee on this page uses it."
          act={{ label: "Save", icon: "confirm", run: save, blocked }}
          onClose={() => {
            setOpen(false);
            if (start) window.history.replaceState(null, "", "/ai");
          }}
        >
          <div className={`${s.fields} ${s.two}`}>
            <Field label="1 credit, ₹" inputMode="decimal" value={inr} onChange={(e) => setInr(e.target.value)} />
            <Field label="1 dollar, ₹" inputMode="decimal" value={fx} onChange={(e) => setFx(e.target.value)} />
          </div>
        </Dialog>
      )}
    </>
  );
}
