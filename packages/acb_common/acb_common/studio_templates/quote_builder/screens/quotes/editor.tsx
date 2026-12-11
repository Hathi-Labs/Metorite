import type { ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Label,
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Separator, Textarea, formatMoney,
} from "@cc/ui/blocks";

import { emptyLine, formTotals, lineInput, numberOf, type LineForm, type QuoteForm } from "./data";
import { GST_RATES, MAX_LINES, STATUSES, lineAmounts, type QuoteStatus } from "./quote";

/** Money in paise as the full amount: ₹1,25,000 or ₹1,250.50. */
export const rupees = (paise: number) => formatMoney({ minor: paise, currency: "INR" }, { compact: false });

interface EditorProps {
  form: QuoteForm;
  /** True for a sample: the editor says that nothing is saved. */
  sample: boolean;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  onChange: (form: QuoteForm) => void;
}

/** One labelled field with its error under it, linked for a screen reader (M8). */
function Field(props: { id: string; label: string; error?: string; children: ReactNode; hint?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={props.id}>{props.label}</Label>
      {props.children}
      {props.error ? (
        <p id={`${props.id}-error`} className="text-xs text-destructive">{props.error}</p>
      ) : props.hint ? (
        <p className="text-xs text-muted-foreground">{props.hint}</p>
      ) : null}
    </div>
  );
}

const errorProps = (id: string, error?: string) =>
  error ? { "aria-invalid": true as const, "aria-describedby": `${id}-error` } : {};

/** The editor of one quote: the customer, the lines, the terms, and beside them the totals and the details. */
export function QuoteEditor({ form, sample, problems, onChange }: EditorProps) {
  const set = <K extends keyof QuoteForm>(key: K, value: QuoteForm[K]) => onChange({ ...form, [key]: value });
  const setLine = (key: string, patch: Partial<LineForm>) =>
    onChange({ ...form, lines: form.lines.map((l) => (l.key === key ? { ...l, ...patch } : l)) });
  const totals = formTotals(form);
  const full = form.lines.length >= MAX_LINES;

  return (
    <div className="flex flex-col gap-4">
      {sample ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>This is a sample quote</AlertTitle>
            <AlertDescription>
              Change anything to see the totals move. Nothing here is saved until you press Save as a new quote.
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <div className="grid gap-4 @[72rem]:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Customer</CardTitle>
              <CardDescription>Who the quote is for. The quote prints these details.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3 @[40rem]:grid-cols-2">
              <Field id="q-customer" label="Customer name" error={problems.customer}>
                <Input id="q-customer" value={form.customer} placeholder="Meera Iyer" autoComplete="off"
                  onChange={(e) => set("customer", e.target.value)} {...errorProps("q-customer", problems.customer)} />
              </Field>
              <Field id="q-company" label="Company">
                <Input id="q-company" value={form.company} placeholder="Sahyadri Foods" autoComplete="off"
                  onChange={(e) => set("company", e.target.value)} />
              </Field>
              <Field id="q-email" label="Email" error={problems.email}>
                <Input id="q-email" type="email" value={form.email} placeholder="name@company.in" autoComplete="off"
                  onChange={(e) => set("email", e.target.value)} {...errorProps("q-email", problems.email)} />
              </Field>
              <Field id="q-phone" label="Phone">
                <Input id="q-phone" type="tel" value={form.phone} placeholder="+91 98450 67890" autoComplete="off"
                  onChange={(e) => set("phone", e.target.value)} />
              </Field>
              <div className="@[40rem]:col-span-2">
                <Field id="q-address" label="Billing address">
                  <Textarea id="q-address" rows={2} value={form.address} placeholder="Street, city, PIN and state"
                    onChange={(e) => set("address", e.target.value)} />
                </Field>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Line items</CardTitle>
              <CardDescription>Each line is quantity times unit price, less its own discount.</CardDescription>
            </CardHeader>
            <CardContent className="@container flex flex-col gap-3">
              <div aria-hidden className="hidden gap-2 px-1 text-[11px] font-medium text-muted-foreground @[44rem]:grid @[44rem]:grid-cols-[minmax(0,1fr)_4.5rem_4.5rem_7rem_4.5rem_7.5rem_2rem]">
                <span>Item</span>
                <span className="text-right">Qty</span>
                <span>Unit</span>
                <span className="text-right">Unit price</span>
                <span className="text-right">Disc. %</span>
                <span className="text-right">Amount</span>
                <span />
              </div>
              <ol className="flex flex-col gap-3 @[44rem]:gap-2">
                {form.lines.map((line, i) => (
                  <LineRow key={line.key} line={line} place={i + 1} error={problems[`line:${line.key}`]}
                    onChange={(patch) => setLine(line.key, patch)}
                    onRemove={form.lines.length > 1 ? () => onChange({ ...form, lines: form.lines.filter((l) => l.key !== line.key) }) : undefined} />
                ))}
              </ol>
              {problems.lines ? <p className="text-xs text-destructive">{problems.lines}</p> : null}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Button variant="secondary" size="sm" icon="Plus" disabled={full}
                  onClick={() => onChange({ ...form, lines: [...form.lines, emptyLine()] })}>
                  Add line
                </Button>
                <span className="text-xs text-muted-foreground">
                  {full ? `A quote holds up to ${MAX_LINES} lines.` : `${form.lines.length} of ${MAX_LINES} lines`}
                </span>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Terms and notes</CardTitle>
              <CardDescription>Payment terms, delivery and anything the customer must know.</CardDescription>
            </CardHeader>
            <CardContent>
              <Textarea id="q-terms" aria-label="Terms and notes" rows={3} value={form.terms}
                onChange={(e) => set("terms", e.target.value)} />
            </CardContent>
          </Card>
        </div>

        <div className="flex flex-col gap-4 @[72rem]:sticky @[72rem]:top-4 @[72rem]:self-start">
          <Card>
            <CardHeader>
              <CardTitle>Total</CardTitle>
            </CardHeader>
            <CardContent>
              <Totals totals={totals} discount={numberOf(form.discount) ?? 0} tax={numberOf(form.tax) ?? 0} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Details</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3 @[40rem]:grid-cols-2 @[72rem]:grid-cols-1">
              <Field id="q-number" label="Quote number" error={problems.number}>
                <Input id="q-number" value={form.number} onChange={(e) => set("number", e.target.value)}
                  {...errorProps("q-number", problems.number)} />
              </Field>
              <Field id="q-status" label="Status">
                <Select value={form.status} onValueChange={(v) => set("status", v as QuoteStatus)}>
                  <SelectTrigger aria-label="Status"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {STATUSES.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
              <Field id="q-issued" label="Issued on">
                <Input id="q-issued" type="date" value={form.issuedOn} onChange={(e) => set("issuedOn", e.target.value)} />
              </Field>
              <Field id="q-valid" label="Valid until" error={problems.validUntil}>
                <Input id="q-valid" type="date" value={form.validUntil} onChange={(e) => set("validUntil", e.target.value)}
                  {...errorProps("q-valid", problems.validUntil)} />
              </Field>
              <Field id="q-tax" label="GST rate" error={problems.tax} hint="Check the rate of each item on gst.gov.in.">
                <Select value={form.tax} onValueChange={(v) => set("tax", v)}>
                  <SelectTrigger aria-label="GST rate"><SelectValue placeholder="Choose a rate" /></SelectTrigger>
                  <SelectContent>
                    {GST_RATES.map((r) => <SelectItem key={r} value={String(r)}>{r === 0 ? "No GST (0%)" : `${r}%`}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
              <Field id="q-discount" label="Discount on the quote (%)" error={problems.discount}
                hint="Comes off after the line discounts.">
                <Input id="q-discount" inputMode="decimal" value={form.discount} placeholder="0"
                  onChange={(e) => set("discount", e.target.value)} {...errorProps("q-discount", problems.discount)} />
              </Field>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

/** One line of the editor: a row of boxes on a wide card, and a small block on a phone. */
function LineRow(props: {
  line: LineForm; place: number; error?: string; onChange: (patch: Partial<LineForm>) => void; onRemove?: () => void;
}) {
  const { line, place, error, onChange, onRemove } = props;
  const input = lineInput(line);
  const amount = lineAmounts({ ...input, quantity: input.quantity ?? 0, unitPrice: input.unitPrice ?? 0 });
  const id = (part: string) => `line-${line.key}-${part}`;
  const small = "text-[11px] text-muted-foreground @[44rem]:sr-only";
  return (
    <li className="rounded-lg border border-border p-3 @[44rem]:rounded-none @[44rem]:border-0 @[44rem]:p-0">
      <div className="grid grid-cols-2 gap-2 @[44rem]:grid-cols-[minmax(0,1fr)_4.5rem_4.5rem_7rem_4.5rem_7.5rem_2rem] @[44rem]:items-start">
        <div className="col-span-2 flex min-w-0 flex-col gap-1 @[44rem]:col-span-1">
          <Label htmlFor={id("item")} className={small}>Item {place}</Label>
          <Input id={id("item")} value={line.item} placeholder="What you supply" aria-label={`Item ${place}`}
            onChange={(e) => onChange({ item: e.target.value })} {...errorProps(id("row"), error)} />
          <Input value={line.detail} placeholder="Description (optional)" aria-label={`Description of item ${place}`}
            inputSize="sm" onChange={(e) => onChange({ detail: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={id("qty")} className={small}>Quantity</Label>
          <Input id={id("qty")} inputMode="decimal" className="text-right tabular-nums" value={line.quantity}
            aria-label={`Quantity of item ${place}`} onChange={(e) => onChange({ quantity: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={id("unit")} className={small}>Unit</Label>
          <Input id={id("unit")} value={line.unit} placeholder="nos" aria-label={`Unit of item ${place}`}
            onChange={(e) => onChange({ unit: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={id("price")} className={small}>Unit price (₹)</Label>
          <Input id={id("price")} inputMode="decimal" className="text-right tabular-nums" value={line.price} placeholder="0.00"
            aria-label={`Unit price of item ${place}, in rupees`} onChange={(e) => onChange({ price: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={id("disc")} className={small}>Discount (%)</Label>
          <Input id={id("disc")} inputMode="decimal" className="text-right tabular-nums" value={line.discount} placeholder="0"
            aria-label={`Discount of item ${place}, in percent`} onChange={(e) => onChange({ discount: e.target.value })} />
        </div>
        <div className="col-span-2 flex items-center justify-between gap-2 @[44rem]:col-span-1 @[44rem]:block @[44rem]:pt-2 @[44rem]:text-right">
          <span className={small}>Amount</span>
          <span className="text-sm font-medium tabular-nums text-foreground">{rupees(amount.net)}</span>
        </div>
        <div className="col-span-2 flex justify-end @[44rem]:col-span-1 @[44rem]:pt-0.5">
          {onRemove ? (
            <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove item ${place}`} onClick={onRemove} />
          ) : null}
        </div>
      </div>
      {error ? <p id={`${id("row")}-error`} className="mt-1 text-xs text-destructive">{error}</p> : null}
    </li>
  );
}

/** The totals of a quote, as the customer reads them. */
export function Totals(props: { totals: ReturnType<typeof formTotals>; discount: number; tax: number; large?: boolean }) {
  const { totals, discount, tax } = props;
  const row = (label: string, value: string, muted = false) => (
    <div className="flex items-baseline justify-between gap-4 text-sm">
      <dt className={muted ? "text-muted-foreground" : "text-foreground"}>{label}</dt>
      <dd className="tabular-nums text-foreground">{value}</dd>
    </div>
  );
  return (
    <dl className="flex flex-col gap-2" aria-live="polite">
      {row("Subtotal", rupees(totals.subtotal), true)}
      {totals.lineDiscounts > 0 ? row("Line discounts", `- ${rupees(totals.lineDiscounts)}`, true) : null}
      {totals.quoteDiscount > 0 ? row(`Discount on the quote (${discount}%)`, `- ${rupees(totals.quoteDiscount)}`, true) : null}
      {row("Taxable value", rupees(totals.taxable), true)}
      {row(tax > 0 ? `GST (${tax}%)` : "GST", rupees(totals.tax), true)}
      <Separator className="my-1" />
      <div className="flex items-baseline justify-between gap-4">
        <dt className="text-sm font-semibold text-foreground">Total</dt>
        <dd className={`${props.large ? "text-2xl" : "text-xl"} font-semibold tabular-nums text-foreground`}>{rupees(totals.total)}</dd>
      </div>
    </dl>
  );
}
