"use client";

/**
 * "Add credits" for an admin (task 7139). Spec: `operator_console_money.md` §3c.
 *
 * Until a customer can pay here, the button opens a small dialog that sends a
 * request to us. It charges nothing and adds nothing. When payment comes, the
 * same button opens the payment.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { creditsToRupees, formatRupees, shownRate } from "@/app/settings/billing/lib/billing";
import { AMOUNTS, amountBlocked, requestText, sendAsk, type CreditState } from "@/lib/creditAsk";

/** A small line for a person who is stuck. Nothing with no address. */
export function NeedHelp({ contact }: { contact?: string | null }) {
  const address = contact?.trim();
  if (!address) return null;
  return (
    <p className="text-xs text-muted-foreground">
      Need help?{" "}
      <a className="underline underline-offset-2" href={`mailto:${address}`}>
        {address}
      </a>
    </p>
  );
}

export default function AddCredits({
  state,
  canBuy,
  variant = "primary",
}: {
  state: CreditState;
  /** The right to spend, `billing:purchase`. Without it, only an open request shows. */
  canBuy: boolean;
  /** `secondary` in the line above a page, which can hold this button too. */
  variant?: "primary" | "secondary";
}) {
  const [open, setOpen] = useState(false);
  const [amount, setAmount] = useState(String(AMOUNTS[1]));
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  if (state.creditRequest) {
    return <span className="text-xs text-muted-foreground">{requestText(state.creditRequest)}</span>;
  }
  if (!canBuy) return null;
  const blocked = amountBlocked(amount);
  const rate = shownRate(state.inrPerCredit);
  const send = async () => {
    setBusy(true);
    const why = await sendAsk("credit-request", { credits: Number(amount) });
    setBusy(false);
    setFailed(why);
    if (!why) setOpen(false);
  };
  return (
    <>
      <Button size="sm" variant={variant} icon="Plus" onClick={() => setOpen(true)}>
        Add credits
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Add credits" size="sm">
        <div className="space-y-3 px-3 py-3">
          <p className="text-xs text-foreground">
            Choose how many credits you need. We get your request and contact you. You pay nothing now.
          </p>
          <div className="flex flex-wrap gap-2">
            {AMOUNTS.map((n) => (
              <Button
                key={n}
                size="sm"
                variant="secondary"
                aria-pressed={amount === String(n)}
                selected={amount === String(n)}
                onClick={() => setAmount(String(n))}
              >
                {n.toLocaleString("en-IN")}
              </Button>
            ))}
          </div>
          <Input
            aria-label="Credits"
            inputMode="numeric"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          <p className="text-xs text-muted-foreground" role={failed ? "alert" : undefined}>
            {failed ??
              blocked ??
              (rate === null ? "" : `About ${formatRupees(creditsToRupees(Number(amount), rate))} before tax`)}
          </p>
          <NeedHelp contact={state.creditContact} />
        </div>
        <div className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-3 py-2">
          <Button size="sm" variant="secondary" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button size="sm" loading={busy} disabled={blocked !== null} onClick={() => void send()}>
            Send request
          </Button>
        </div>
      </Modal>
    </>
  );
}
