import { Badge, Separator, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@cc/ui/blocks";

import { formTotals, lineInput, numberOf, type QuoteForm } from "./data";
import { Totals, rupees } from "./editor";
import { dayText, lineAmounts, statusOf } from "./quote";

/**
 * Each cell of the kit table has a floor of 7rem, so the six columns of a quote squeeze the item. Each cell here
 * names its own floor, an arbitrary value that the screen CSS defines after the kit CSS, so it wins.
 *
 * The quote as the customer reads it: one page with the number, the dates, who it is for, each line, the totals
 * and the terms. It is laid out for print: the `print:` classes drop the frame of the card, so a print path gives
 * a clean page.
 */
export function QuoteDocument({ form, preparedBy }: { form: QuoteForm; preparedBy: string }) {
  const totals = formTotals(form);
  const status = statusOf(form.status);
  const lines = form.lines.filter((l) => l.item.trim());
  return (
    <article
      aria-label={`Quote ${form.number}`}
      className="@container mx-auto w-full max-w-3xl rounded-xl border border-border bg-card p-5 text-card-foreground shadow-sm @[40rem]:p-10 print:max-w-none print:border-0 print:p-0 print:shadow-none"
    >
      <header className="flex flex-wrap items-start justify-between gap-6">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Quotation</p>
          <h3 className="mt-1 break-words text-2xl font-semibold text-foreground">{form.number}</h3>
          <div className="mt-2 print:hidden">
            <Badge variant={status.badge}>{status.label}</Badge>
          </div>
        </div>
        <dl className="grid grid-cols-[auto_auto] gap-x-6 gap-y-1 text-sm">
          <dt className="text-muted-foreground">Issued on</dt>
          <dd className="text-right tabular-nums text-foreground">{dayText(form.issuedOn) || "-"}</dd>
          <dt className="text-muted-foreground">Valid until</dt>
          <dd className="text-right tabular-nums text-foreground">{dayText(form.validUntil) || "-"}</dd>
          {preparedBy ? (
            <>
              <dt className="text-muted-foreground">Prepared by</dt>
              <dd className="text-right text-foreground">{preparedBy}</dd>
            </>
          ) : null}
        </dl>
      </header>

      <Separator className="my-6" />

      <section aria-label="Bill to" className="flex flex-col gap-0.5 text-sm">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Bill to</p>
        <p className="mt-1 font-medium text-foreground">{form.customer || "-"}</p>
        {form.company ? <p className="text-foreground">{form.company}</p> : null}
        {form.address ? <p className="whitespace-pre-line text-muted-foreground">{form.address}</p> : null}
        {form.email || form.phone ? (
          <p className="break-words text-muted-foreground">{[form.email, form.phone].filter(Boolean).join("  ·  ")}</p>
        ) : null}
      </section>

      <div className="mt-6">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-8">#</TableHead>
              <TableHead className="w-full">Item</TableHead>
              <TableHead className="hidden w-px whitespace-nowrap text-right @[36rem]:table-cell">Qty</TableHead>
              <TableHead className="hidden w-px whitespace-nowrap text-right @[36rem]:table-cell">Unit price</TableHead>
              <TableHead className="hidden w-px whitespace-nowrap text-right @[36rem]:table-cell">Disc.</TableHead>
              <TableHead className="w-px whitespace-nowrap text-right">Amount</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {lines.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} className="h-16 text-center text-muted-foreground">This quote has no lines yet.</TableCell>
              </TableRow>
            ) : (
              lines.map((line, i) => {
                const input = lineInput(line);
                const a = lineAmounts({ ...input, quantity: input.quantity ?? 0, unitPrice: input.unitPrice ?? 0 });
                const qty = `${input.quantity ?? 0}${line.unit ? ` ${line.unit}` : ""}`;
                const disc = input.discountPercent ? `${input.discountPercent}%` : "";
                return (
                  <TableRow key={line.key}>
                    <TableCell className="min-w-[2rem] align-top tabular-nums text-muted-foreground">{i + 1}</TableCell>
                    <TableCell className="min-w-[12rem] align-top">
                      <div className="font-medium text-foreground">{line.item}</div>
                      {line.detail ? <div className="text-xs text-muted-foreground">{line.detail}</div> : null}
                      <div className="text-xs text-muted-foreground @[36rem]:hidden">
                        {qty} x {rupees(input.unitPrice ?? 0)}{disc ? `, less ${disc}` : ""}
                      </div>
                    </TableCell>
                    <TableCell className="hidden min-w-[4rem] whitespace-nowrap text-right align-top tabular-nums @[36rem]:table-cell">{qty}</TableCell>
                    <TableCell className="hidden min-w-[4rem] whitespace-nowrap text-right align-top tabular-nums @[36rem]:table-cell">{rupees(input.unitPrice ?? 0)}</TableCell>
                    <TableCell className="hidden min-w-[3rem] whitespace-nowrap text-right align-top tabular-nums text-muted-foreground @[36rem]:table-cell">{disc || "-"}</TableCell>
                    <TableCell className="min-w-[4rem] whitespace-nowrap text-right align-top font-medium tabular-nums">{rupees(a.net)}</TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </div>

      <div className="mt-4 flex justify-end">
        <div className="w-full @[36rem]:max-w-xs">
          <Totals totals={totals} discount={numberOf(form.discount) ?? 0} tax={numberOf(form.tax) ?? 0} large />
        </div>
      </div>

      {form.terms ? (
        <section aria-label="Terms" className="mt-8 text-sm">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Terms and notes</p>
          <p className="mt-1 whitespace-pre-line text-muted-foreground">{form.terms}</p>
        </section>
      ) : null}

      <p className="mt-8 text-xs text-muted-foreground">All amounts are in Indian rupees. GST is on the value after discounts.</p>
    </article>
  );
}
