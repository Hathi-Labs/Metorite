"use client";

/**
 * The sums of a quote: the subtotal, each tax and the total (CRX 10g-6d, task 7510,
 * crm_complete.md §16 10g).
 *
 * Interaction: a member reads the total under the products. With no tax sum, the words say why and
 * what to do. On a draft, one tick turns the GST of this quote off or on, and a save works it out.
 *
 * ⚠️ It adds nothing. Each sum is a text of the gateway. On a form with unsaved changes, each old
 * sum reads "Was ₹…".
 *
 * Fence: `recordQuotes.live.test.tsx`.
 */

import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";

import { NO_PRICE, SAVE_AGAIN, SAVE_FOR_SUMS, stateWords, sumText, TAX_LINE, TAX_ON, TAX_ON_HELP, taxLabel, taxWhy, type Quote } from "../lib/quotes";

/** *tick*: the choice of the member on a draft. Absent: the quote does not change. *again*: save with no change. */
export default function QuoteTotals({ quote, dirty = false, tick }: {
  quote: Quote;
  dirty?: boolean;
  tick?: { off: boolean; set: (off: boolean) => void; again: () => void; saving: boolean };
}) {
  const { tax, currency, subtotal, state } = quote;
  const taxed = tax !== undefined && tax.total !== null;
  const was = (amount: string) => (dirty ? `Was ${sumText(amount, currency)}` : sumText(amount, currency));
  // The state is of the saved quote, so an unsaved line never reads as "No products yet".
  const none = !tick ? NO_PRICE : dirty ? "After you save" : state === "needs_price" ? "Waits for a price" : stateWords(quote);
  const why = dirty ? "" : taxWhy(quote, !tick);
  return (
    <section aria-label="Totals" data-quote-totals="" className="space-y-1 border-t border-border pt-3">
      <Sum label="Subtotal" strong={!taxed} muted={dirty || subtotal === null}>
        {subtotal === null ? none : was(subtotal)}
      </Sum>
      {taxed ? (
        <>
          {tax.rows.map((row) => (
            <Sum key={`${row.name} ${row.rate}`} label={taxLabel(row, currency)} muted={dirty}>
              {was(row.amount)}
            </Sum>
          ))}
          <Sum label="Total" strong muted={dirty}>
            {was(tax.total!)}
          </Sum>
        </>
      ) : (
        <p className="text-right text-[11px] text-muted-foreground">{TAX_LINE}</p>
      )}
      {why ? (
        <p className="break-words text-xs text-muted-foreground" data-quote-tax-why="">
          {why}
        </p>
      ) : null}
      {/* Save is off on a form with no change, and only a save reads the GST settings of now. */}
      {why && tick && tax?.reason === "no_seller" ? (
        <Button variant="secondary" size="sm" disabled={tick.saving} onClick={tick.again}>
          {SAVE_AGAIN}
        </Button>
      ) : null}
      {tax && tick && currency === "INR" ? (
        <div className="pt-1">
          <label className="flex min-h-6 items-center gap-2 text-xs text-foreground">
            <Checkbox checked={!tick.off} onChange={(e) => tick.set(!e.target.checked)} aria-describedby="quote-tax-help" />
            {TAX_ON}
          </label>
          <p id="quote-tax-help" className="break-words text-[11px] text-muted-foreground">
            {TAX_ON_HELP}
          </p>
        </div>
      ) : null}
      {dirty ? <p className="text-xs text-warning">{SAVE_FOR_SUMS}</p> : null}
    </section>
  );
}

function Sum({ label, strong = false, muted, children }: { label: string; strong?: boolean; muted: boolean; children: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className={`min-w-0 break-words text-xs ${strong ? "font-medium text-foreground" : "text-muted-foreground"}`}>{label}</span>
      <span
        className={`break-words text-right tabular-nums ${muted ? "text-xs text-muted-foreground" : strong ? "text-sm font-semibold text-foreground" : "text-xs text-foreground"}`}
      >
        {children}
      </span>
    </div>
  );
}
