import { useState, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Icon, Input, Label, Select,
  SelectContent, SelectItem, SelectTrigger, SelectValue, Textarea, formatMoney,
} from "@cc/ui/blocks";
import type { PickedFile, StudioDataDoor } from "@cc/ui/blocks";

import { emptyLine, formTotal, lineAmount, newKey, type ClaimForm, type LineForm, type Receipt } from "./data";
import { CATEGORIES, MAX_LINES, MAX_RECEIPTS, RECEIPT_TYPES, byCategory, categoryLabel, paiseOf } from "./expense";

/** Money in paise as the full amount: ₹1,25,000 or ₹1,250.50. */
export const rupees = (paise: number) => formatMoney({ minor: paise, currency: "INR" }, { compact: false });

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The size of a file as a member reads it: "512 B", "48 KB", "2.1 MB". */
export function sizeText(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1000) return `${Math.round(bytes)} B`;
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000))} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

/** The short name of the type of a receipt. */
export function typeText(mime: string): string {
  const t = mime.split(";")[0].trim().toLowerCase();
  return t === "application/pdf" ? "PDF" : t === "image/png" ? "PNG" : t === "image/jpeg" ? "JPEG" : "";
}

/** The words of a page that cannot take a receipt: the door has no picker. */
export const NO_RECEIPTS_HERE = "This page cannot attach a file, because file uploads are off for this workspace. Keep the paper receipt, and give it to finance.";

interface EditorProps {
  form: ClaimForm;
  /** True for a sample: the editor says that nothing is saved. */
  sample: boolean;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  today: string;
  door: StudioDataDoor;
  onChange: (form: ClaimForm) => void;
  /** Adds a receipt that the member picked. The pick ends later, so the screen adds it to the claim that is open then. */
  onReceipt: (receipt: Receipt) => void;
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

/** The editor of one claim: what it is for, each expense, and the receipts. */
export function ClaimEditor({ form, sample, problems, today, door, onChange, onReceipt }: EditorProps) {
  const set = <K extends keyof ClaimForm>(key: K, value: ClaimForm[K]) => onChange({ ...form, [key]: value });
  const setLine = (key: string, patch: Partial<LineForm>) =>
    onChange({ ...form, lines: form.lines.map((l) => (l.key === key ? { ...l, ...patch } : l)) });
  const total = formTotal(form);
  const parts = byCategory(form.lines.map((l) => ({ category: l.category, amount: paiseOf(l.amount) })));

  return (
    <div className="@container flex flex-col gap-4">
      {sample ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>This is a sample claim</AlertTitle>
            <AlertDescription>
              Change anything to see how it works. Nothing here is saved until you save it as a new claim. The new claim keeps the title
              and the expenses, in your name. It takes no person and no decision of the sample.
            </AlertDescription>
          </div>
        </Alert>
      ) : null}
      {form.status === "rejected" && form.rejectionReason ? (
        <Alert icon="MessageSquareWarning">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>Why it was rejected</AlertTitle>
            <AlertDescription>{form.rejectionReason} Change the claim, then send it again.</AlertDescription>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>What the claim is for</CardTitle>
          <CardDescription>The approver reads this first. {form.claimant ? `It is filed in the name of ${form.claimant}.` : ""}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <div className="@[44rem]:col-span-2">
            <Field id="c-title" label="Title" error={problems.title}>
              <Input id="c-title" value={form.title} placeholder="Client visit to Pune" autoComplete="off"
                onChange={(e) => set("title", e.target.value)} {...errorProps("c-title", problems.title)} />
            </Field>
          </div>
          <Field id="c-team" label="Team">
            <Input id="c-team" value={form.team} placeholder="Sales" autoComplete="off" onChange={(e) => set("team", e.target.value)} />
          </Field>
          <Field id="c-number" label="Claim number" error={problems.number}>
            <Input id="c-number" value={form.number} onChange={(e) => set("number", e.target.value)} {...errorProps("c-number", problems.number)} />
          </Field>
          <div className="@[44rem]:col-span-2">
            <Field id="c-note" label="Note to the approver" hint="Optional. Say anything that the expenses do not show.">
              <Textarea id="c-note" rows={2} value={form.note} onChange={(e) => set("note", e.target.value)} />
            </Field>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Expenses</CardTitle>
          <CardDescription>One line for each bill: the day, the category, the amount in rupees and what it was for.</CardDescription>
        </CardHeader>
        <CardContent className="@container flex flex-col gap-3">
          <div aria-hidden className="hidden gap-2 px-1 text-xs font-medium text-muted-foreground @[44rem]:grid @[44rem]:grid-cols-[9.5rem_11rem_minmax(0,1fr)_8rem_2rem]">
            <span>Day</span>
            <span>Category</span>
            <span>What it was for</span>
            <span className="text-right">Amount (₹)</span>
            <span />
          </div>
          {form.lines.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-sm text-muted-foreground">
              No expense yet. Add one line for each bill.
            </p>
          ) : (
            <ol className="flex flex-col gap-3 @[44rem]:gap-2">
              {form.lines.map((line, i) => (
                <LineRow key={line.key} line={line} place={i + 1} today={today} error={problems[`line:${line.key}`]}
                  onChange={(patch) => setLine(line.key, patch)}
                  onRemove={() => onChange({ ...form, lines: form.lines.filter((l) => l.key !== line.key) })} />
              ))}
            </ol>
          )}
          {problems.lines ? <p className="text-xs text-destructive">{problems.lines}</p> : null}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button variant="secondary" size="sm" icon="Plus" disabled={form.lines.length >= MAX_LINES}
              onClick={() => onChange({ ...form, lines: [...form.lines, emptyLine(today)] })}>
              Add an expense
            </Button>
            <span className="text-sm text-muted-foreground">
              Total <span className="font-semibold tabular-nums text-foreground">{rupees(total)}</span>
            </span>
          </div>
          {parts.length > 1 ? (
            <p className="text-xs text-muted-foreground">{parts.map((p) => [categoryLabel(p.category), rupees(p.amount)].join(" ")).join(" · ")}</p>
          ) : null}
        </CardContent>
      </Card>

      <ReceiptsEditor form={form} sample={sample} door={door} error={problems.receipts}
        onRemove={(key) => onChange({ ...form, receipts: form.receipts.filter((r) => r.key !== key) })} onReceipt={onReceipt} />
    </div>
  );
}

/** One expense of the editor: a row of boxes on a wide card, and a small block on a phone. */
function LineRow(props: { line: LineForm; place: number; today: string; error?: string; onChange: (patch: Partial<LineForm>) => void; onRemove: () => void }) {
  const { line, place, today, error, onChange, onRemove } = props;
  const id = (part: string) => `line-${line.key}-${part}`;
  const small = "text-xs text-muted-foreground @[44rem]:sr-only";
  return (
    <li className="rounded-lg border border-border p-3 @[44rem]:rounded-none @[44rem]:border-0 @[44rem]:p-0">
      <div className="grid grid-cols-2 gap-2 @[44rem]:grid-cols-[9.5rem_11rem_minmax(0,1fr)_8rem_2rem] @[44rem]:items-start">
        <div className="flex min-w-0 flex-col gap-1">
          <Label htmlFor={id("day")} className={small}>Day</Label>
          <Input id={id("day")} type="date" max={today} value={line.spentOn} aria-label={`Day of expense ${place}`}
            onChange={(e) => onChange({ spentOn: e.target.value })} {...errorProps(id("row"), error)} />
        </div>
        <div className="flex min-w-0 flex-col gap-1">
          {/* A label with no input of its own: the trigger names its category for a screen reader. */}
          <Label className={small}>Category</Label>
          <Select value={line.category} onValueChange={(v) => onChange({ category: v as LineForm["category"] })}>
            <SelectTrigger aria-label={`Category of expense ${place}`}><SelectValue placeholder="Choose" /></SelectTrigger>
            <SelectContent>
              {CATEGORIES.map((c) => <SelectItem key={c.id} value={c.id}>{c.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <div className="col-span-2 flex min-w-0 flex-col gap-1 @[44rem]:col-span-1">
          <Label htmlFor={id("reason")} className={small}>What it was for</Label>
          <Input id={id("reason")} value={line.reason} placeholder="Cab from the airport to the office" autoComplete="off"
            aria-label={`What expense ${place} was for`} onChange={(e) => onChange({ reason: e.target.value })} />
        </div>
        <div className="flex min-w-0 flex-col gap-1">
          <Label htmlFor={id("amount")} className={small}>Amount (₹)</Label>
          <Input id={id("amount")} inputMode="decimal" className="text-right tabular-nums" value={line.amount} placeholder="0.00"
            aria-label={`Amount of expense ${place}, in rupees`} onChange={(e) => onChange({ amount: e.target.value })} />
        </div>
        <div className="flex items-end justify-end @[44rem]:items-start @[44rem]:pt-0.5">
          <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove expense ${place}`} onClick={onRemove} />
        </div>
      </div>
      {error ? <p id={`${id("row")}-error`} className="mt-1 text-xs text-destructive">{error}</p> : null}
    </li>
  );
}

/** The receipts of the editor: each file of the claim, and a button that asks the page to pick one more. */
function ReceiptsEditor(props: { form: ClaimForm; sample: boolean; door: StudioDataDoor; error?: string; onRemove: (key: string) => void; onReceipt: (r: Receipt) => void }) {
  const { form, door, error, onRemove, onReceipt } = props;
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  const canPick = typeof door.pickFile === "function";
  const full = form.receipts.length >= MAX_RECEIPTS;
  const pick = () => {
    if (!door.pickFile || picking || full) return;
    setPicking(true);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: "claim", field: "receipts", accept: RECEIPT_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (file) onReceipt({ key: newKey(), id: file.id, name: file.name, mime: file.mime, size: file.size });
      },
      (e: unknown) => setPickError(e instanceof Error && e.message ? e.message : "The file did not upload. Try again."),
    ).finally(() => setPicking(false));
  };
  const savedCount = form.receipts.filter((r) => !r.name).length;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Receipts</CardTitle>
        <CardDescription>A photo or a PDF of each bill, up to {MAX_RECEIPTS}. A photo loses its location and camera details when it uploads.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {form.receipts.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-sm text-muted-foreground">No receipt yet.</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label="Receipts of the claim">
            {form.receipts.map((r, i) => (
              <li key={r.key} className="flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2">
                <Icon name={r.mime === "application/pdf" ? "FileText" : r.name ? "Image" : "Paperclip"} size={16} className="shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-sm text-foreground">{r.name || `Receipt ${i + 1}`}</span>
                  <span className="truncate text-xs text-muted-foreground">
                    {r.name
                      ? [typeText(r.mime), sizeText(r.size), r.id ? "Not saved yet" : "The preview keeps this file on this screen only. It is not saved."].filter(Boolean).join(" · ")
                      : "Saved with the claim"}
                  </span>
                </span>
                <Button variant="ghost" size="sm" onClick={() => onRemove(r.key)} aria-label={`Remove receipt ${i + 1}`}>Remove</Button>
              </li>
            ))}
          </ul>
        )}
        {error ? <p className="text-xs text-destructive">{error}</p> : null}
        {pickError ? <p role="alert" className="text-xs text-destructive">{pickError}</p> : null}
        {canPick ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button variant="secondary" size="sm" icon="Paperclip" loading={picking} disabled={picking || full} onClick={pick}>Add a receipt</Button>
            <span className="text-xs text-muted-foreground">
              {full ? `A claim holds up to ${MAX_RECEIPTS} receipts.` : form.receipts.length > savedCount ? "A new receipt is kept when you save the claim." : ""}
            </span>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">{NO_RECEIPTS_HERE}</p>
        )}
      </CardContent>
    </Card>
  );
}

/** The amount of an expense for a list: the full rupees, or a dash. */
export const lineRupees = (line: LineForm) => (lineAmount(line) ? rupees(lineAmount(line)) : "-");
