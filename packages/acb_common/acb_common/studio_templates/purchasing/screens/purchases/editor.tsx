import type { ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Label, Textarea,
  formatMoney,
} from "@cc/ui/blocks";

import { emptyItem, emptyQuote, formEstimate, itemTotal, lowestQuote, type ItemForm, type QuoteForm, type RequestForm } from "./data";
import { MAX_ITEMS, MAX_QUOTES } from "./purchase";

/** Money in paise as the full amount: ₹1,25,000 or ₹1,250.50. */
export const rupees = (paise: number) => formatMoney({ minor: paise, currency: "INR" }, { compact: false });

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

interface EditorProps {
  /** True while a write runs: a text that is typed then is lost when the write ends. */
  busy: boolean;
  form: RequestForm;
  /** True for a sample: the editor says that nothing is saved. */
  sample: boolean;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  today: string;
  onChange: (form: RequestForm) => void;
}

/** One labelled field with its error under it, linked for a screen reader. */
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

/** The editor of one request: what and why, the items with an estimate, and the quotes of each vendor. */
export function RequestEditor({ form, sample, busy, problems, today, onChange }: EditorProps) {
  const set = <K extends keyof RequestForm>(key: K, value: RequestForm[K]) => onChange({ ...form, [key]: value });
  const setItem = (key: string, patch: Partial<ItemForm>) =>
    onChange({ ...form, items: form.items.map((l) => (l.key === key ? { ...l, ...patch } : l)) });
  const setQuote = (key: string, patch: Partial<QuoteForm>) =>
    onChange({ ...form, quotes: form.quotes.map((q) => (q.key === key ? { ...q, ...patch } : q)) });
  const estimate = formEstimate(form);
  const lowest = lowestQuote(form, today);

  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      {sample ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>This is a sample request</AlertTitle>
            <AlertDescription>Change anything to see how it works. Nothing here is saved until you save it as a new request. The new request keeps the title, the reason and the items, but not the sample quotes.</AlertDescription>
          </div>
        </Alert>
      ) : null}
      {form.status === "rejected" && form.rejectionReason ? (
        <Alert icon="MessageSquareWarning">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>Why it was rejected</AlertTitle>
            <AlertDescription>{form.rejectionReason} Change the request, then send it again.</AlertDescription>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>What and why</CardTitle>
          <CardDescription>The approver reads this first, so say what the purchase is for.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <div className="@[44rem]:col-span-2">
            <Field id="r-title" label="What do you want to buy?" error={problems.title}>
              <Input id="r-title" value={form.title} placeholder="Laptops for two new designers" autoComplete="off"
                onChange={(e) => set("title", e.target.value)} {...errorProps("r-title", problems.title)} />
            </Field>
          </div>
          <Field id="r-team" label="Team">
            <Input id="r-team" value={form.team} placeholder="Design" autoComplete="off" onChange={(e) => set("team", e.target.value)} />
          </Field>
          <Field id="r-needed" label="Needed by" hint="The approver sees how close this date is.">
            <Input id="r-needed" type="date" value={form.neededBy} onChange={(e) => set("neededBy", e.target.value)} />
          </Field>
          <Field id="r-by" label="Requested by">
            <Input id="r-by" value={form.requestedBy} autoComplete="off" onChange={(e) => set("requestedBy", e.target.value)} />
          </Field>
          <Field id="r-number" label="Request number" error={problems.number}>
            <Input id="r-number" value={form.number} onChange={(e) => set("number", e.target.value)} {...errorProps("r-number", problems.number)} />
          </Field>
          <div className="@[44rem]:col-span-2">
            <Field id="r-reason" label="Why is it needed?">
              <Textarea id="r-reason" rows={3} value={form.reason} placeholder="What it is for, and what happens without it"
                onChange={(e) => set("reason", e.target.value)} />
            </Field>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Items</CardTitle>
          <CardDescription>What to buy, how many, and what you expect each one to cost. The estimate helps the approver.</CardDescription>
        </CardHeader>
        <CardContent className="@container flex flex-col gap-3">
          <div aria-hidden className="hidden gap-2 px-1 text-xs font-medium text-muted-foreground @[44rem]:grid @[44rem]:grid-cols-[minmax(0,1fr)_4.5rem_4.5rem_7.5rem_7.5rem_2rem]">
            <span>Item</span>
            <span className="text-right">Qty</span>
            <span>Unit</span>
            <span className="text-right">Price each (₹)</span>
            <span className="text-right">Estimate</span>
            <span />
          </div>
          <ol className="flex flex-col gap-3 @[44rem]:gap-2">
            {form.items.map((item, i) => (
              <ItemRow key={item.key} item={item} place={i + 1} error={problems[`item:${item.key}`]}
                onChange={(patch) => setItem(item.key, patch)}
                onRemove={() => onChange({ ...form, items: form.items.filter((l) => l.key !== item.key) })} />
            ))}
          </ol>
          {problems.items ? <p className="text-xs text-destructive">{problems.items}</p> : null}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button variant="secondary" size="sm" icon="Plus" disabled={form.items.length >= MAX_ITEMS}
              onClick={() => onChange({ ...form, items: [...form.items, emptyItem()] })}>
              Add item
            </Button>
            <span className="text-sm text-muted-foreground">
              Estimate <span className="font-medium tabular-nums text-foreground">{estimate ? rupees(estimate) : "-"}</span>
            </span>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Vendor quotes</CardTitle>
          <CardDescription>
            Add the price that each vendor gave you, with GST. The approver compares them side by side and chooses one.
          </CardDescription>
        </CardHeader>
        <CardContent className="@container flex flex-col gap-3">
          {form.quotes.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-sm text-muted-foreground">
              No quote yet. Ask two or three vendors for a price, then add each one here.
            </p>
          ) : (
            <ol className="grid gap-3 @[44rem]:grid-cols-2">
              {form.quotes.map((q, i) => (
                <QuoteBox key={q.key} quote={q} place={i + 1} error={problems[`quote:${q.key}`]}
                  onChange={(patch) => setQuote(q.key, patch)}
                  onRemove={() => onChange({ ...form, quotes: form.quotes.filter((x) => x.key !== q.key) })} />
              ))}
            </ol>
          )}
          {problems.quotes ? <p className="text-xs text-destructive">{problems.quotes}</p> : null}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button variant="secondary" size="sm" icon="Plus" disabled={form.quotes.length >= MAX_QUOTES}
              onClick={() => onChange({ ...form, quotes: [...form.quotes, emptyQuote()] })}>
              Add a quote
            </Button>
            <span className="text-sm text-muted-foreground">
              {form.quotes.length >= MAX_QUOTES
                ? `A request holds up to ${MAX_QUOTES} quotes.`
                : lowest ? <>Lowest <span className="font-medium tabular-nums text-foreground">{rupees(lowest)}</span></> : ""}
            </span>
          </div>
        </CardContent>
      </Card>
    </fieldset>
  );
}

/** One item of the editor: a row of boxes on a wide card, and a small block on a phone. */
function ItemRow(props: { item: ItemForm; place: number; error?: string; onChange: (patch: Partial<ItemForm>) => void; onRemove: () => void }) {
  const { item, place, error, onChange, onRemove } = props;
  const id = (part: string) => `item-${item.key}-${part}`;
  const small = "text-xs text-muted-foreground @[44rem]:sr-only";
  return (
    <li className="rounded-lg border border-border p-3 @[44rem]:rounded-none @[44rem]:border-0 @[44rem]:p-0">
      <div className="grid grid-cols-2 gap-2 @[44rem]:grid-cols-[minmax(0,1fr)_4.5rem_4.5rem_7.5rem_7.5rem_2rem] @[44rem]:items-start">
        <div className="col-span-2 flex min-w-0 flex-col gap-1 @[44rem]:col-span-1">
          <Label htmlFor={id("item")} className={small}>Item {place}</Label>
          <Input id={id("item")} value={item.item} placeholder="What to buy" aria-label={`Item ${place}`}
            onChange={(e) => onChange({ item: e.target.value })} {...errorProps(id("row"), error)} />
          <Input value={item.detail} placeholder="Model, size or spec (optional)" aria-label={`Detail of item ${place}`}
            inputSize="sm" onChange={(e) => onChange({ detail: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={id("qty")} className={small}>Quantity</Label>
          <Input id={id("qty")} inputMode="decimal" className="text-right tabular-nums" value={item.quantity}
            aria-label={`Quantity of item ${place}`} onChange={(e) => onChange({ quantity: e.target.value })} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={id("unit")} className={small}>Unit</Label>
          <Input id={id("unit")} value={item.unit} placeholder="nos" aria-label={`Unit of item ${place}`}
            onChange={(e) => onChange({ unit: e.target.value })} />
        </div>
        <div className="col-span-2 flex flex-col gap-1 @[44rem]:col-span-1">
          <Label htmlFor={id("price")} className={small}>Price each (₹)</Label>
          <Input id={id("price")} inputMode="decimal" className="text-right tabular-nums" value={item.price} placeholder="0.00"
            aria-label={`Estimated price of item ${place}, in rupees`} onChange={(e) => onChange({ price: e.target.value })} />
        </div>
        <div className="col-span-2 flex items-center justify-between gap-2 @[44rem]:col-span-1 @[44rem]:block @[44rem]:pt-2 @[44rem]:text-right">
          <span className={small}>Estimate</span>
          <span className="text-sm font-medium tabular-nums text-foreground">{rupees(itemTotal(item))}</span>
        </div>
        <div className="col-span-2 flex justify-end @[44rem]:col-span-1 @[44rem]:pt-0.5">
          <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove item ${place}`} onClick={onRemove} />
        </div>
      </div>
      {error ? <p id={`${id("row")}-error`} className="mt-1 text-xs text-destructive">{error}</p> : null}
    </li>
  );
}

/** One vendor quote of the editor, as a small card. */
function QuoteBox(props: { quote: QuoteForm; place: number; error?: string; onChange: (patch: Partial<QuoteForm>) => void; onRemove: () => void }) {
  const { quote, place, error, onChange, onRemove } = props;
  const id = (part: string) => `quote-${quote.key}-${part}`;
  return (
    <li className="flex min-w-0 flex-col gap-3 rounded-lg border border-border p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-foreground">Quote {place}</span>
        <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove quote ${place}`} onClick={onRemove} />
      </div>
      <div className="grid grid-cols-1 gap-3 @[30rem]:grid-cols-2">
        <Field id={id("vendor")} label="Vendor" error={error}>
          <Input id={id("vendor")} value={quote.vendor} placeholder="Vendor name" autoComplete="off"
            onChange={(e) => onChange({ vendor: e.target.value })} {...errorProps(id("vendor"), error)} />
        </Field>
        <Field id={id("total")} label="Total with GST (₹)">
          <Input id={id("total")} inputMode="decimal" className="text-right tabular-nums" value={quote.total} placeholder="0.00"
            onChange={(e) => onChange({ total: e.target.value })} />
        </Field>
        <Field id={id("days")} label="Delivery in days">
          <Input id={id("days")} inputMode="numeric" className="text-right tabular-nums" value={quote.deliveryDays} placeholder="-"
            onChange={(e) => onChange({ deliveryDays: e.target.value })} />
        </Field>
        <Field id={id("valid")} label="Price valid until">
          <Input id={id("valid")} type="date" value={quote.validUntil} onChange={(e) => onChange({ validUntil: e.target.value })} />
        </Field>
        <Field id={id("terms")} label="Payment terms">
          <Input id={id("terms")} value={quote.terms} placeholder="Such as 30 days credit" autoComplete="off"
            onChange={(e) => onChange({ terms: e.target.value })} />
        </Field>
        <Field id={id("contact")} label="Contact">
          <Input id={id("contact")} value={quote.contact} placeholder="Name, phone or email" autoComplete="off"
            onChange={(e) => onChange({ contact: e.target.value })} />
        </Field>
        <div className="@[30rem]:col-span-2">
          <Field id={id("note")} label="Note">
            <Input id={id("note")} value={quote.note} placeholder="Warranty, freight, anything to compare" autoComplete="off"
              onChange={(e) => onChange({ note: e.target.value })} />
          </Field>
        </div>
      </div>
    </li>
  );
}
