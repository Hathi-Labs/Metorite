import { useEffect, useRef, useState } from "react";

import {
  Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, FileView, Icon, Input, Select, SelectContent, SelectItem,
  SelectTrigger, SelectValue, Tabs, formatMoney,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import {
  lineCount, orderLeft, orderProblems, sameDraft, stockProblems, type OrderDraft, type OrderEffect, type PartForm, type StockDraft,
} from "./data";
import { Field, errorProps } from "./editor";
import {
  MOVES, costOf, dayText, isLate, isLow, isOnOrder, isOut, minus, moveOf, moveStock, numberText, orderQuantity, orderText, quantityText,
  readQuantity, signedText, stockBadge, unitOf, whenText, type MoveKind, type Unit,
} from "./parts";

/** An amount in paise, in the number style of the member. */
export const rupees = (paise: number): string => formatMoney({ minor: paise, currency: "INR" });

/** The words where a member marks an order: the app sends nothing. */
export const NO_SEND = "The app sends nothing to the supplier. Send the order from your own mail or phone first, then mark it here.";

/** The parts of the page that can hold typed text that is not saved. */
export type DraftPart = "stock" | "order";

interface ViewProps {
  form: PartForm;
  sample: boolean;
  /** The day of today, as `2026-12-21`. */
  today: string;
  door: StudioDataDoor;
  busy: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  /** Why the viewer may not write, or null. A viewer with no email writes nothing. */
  block: string | null;
  /** The action that the page opens with. */
  start: MoveKind;
  /** Changes after each change of the stock, so its boxes start empty. */
  version: number;
  /** The last change whose answer was lost and that the page found stored. Boxes that still hold it start empty. */
  stored: { n: number; draft: StockDraft } | null;
  /** True while the form of an order is open. */
  ordering: boolean;
  onOrdering: (open: boolean) => void;
  onStock: (draft: StockDraft) => void;
  onOrder: (draft: OrderDraft) => void;
  onCancelOrder: () => void;
  /** Reads the next lines of a long history. Undefined when the store gives no more. */
  onOlder?: () => void;
  loadingOlder: boolean;
  onDraft: (part: DraftPart, typed: boolean) => void;
}

/** The page of one part: its stock, the change of it, its order, its history and its files. */
export function PartView(props: ViewProps) {
  const { form, sample, today, door } = props;
  const state = stockBadge(form);
  const unit = unitOf(form.unit);
  const value = costOf(form.unitCost, form.onHand);
  const facts: [string, string][] = [
    ["Bin", form.bin || "No bin"],
    ["Supplier", form.supplier || "No supplier"],
    ["Reorder at", form.reorderAt === null ? "No level, so never low" : quantityText(form.reorderAt, form.unit)],
    ["Usual order", form.orderQty === null ? "No usual quantity" : quantityText(form.orderQty, form.unit)],
    [["Cost of one", unit.one].join(" "), form.unitCost === null ? "No cost" : rupees(form.unitCost)],
    ["Value of the stock", value === null ? "Add a cost to see it" : rupees(value)],
  ];
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle className="break-words">{form.name || "No name yet"}</CardTitle>
              <CardDescription className="mt-1 break-words">{form.number}</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {sample ? <Badge variant="outline">Sample</Badge> : null}
              {isLate(form, today) ? <Badge variant="destructive">Late</Badge> : isOnOrder(form) ? <Badge variant="default">On order</Badge> : null}
              <Badge variant={state.badge}>{state.label}</Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 @[48rem]:flex-row @[48rem]:items-start @[48rem]:gap-8">
          <div className="flex shrink-0 flex-col gap-1">
            <p className="text-xs text-muted-foreground">Stock</p>
            <p className="flex items-baseline gap-2">
              <span className={isOut(form) ? "text-4xl font-semibold tabular-nums text-destructive" : "text-4xl font-semibold tabular-nums text-foreground"}>{numberText(form.onHand)}</span>
              <span className="text-sm text-muted-foreground">{form.onHand === 1 ? unit.one : unit.many}</span>
            </p>
            {form.lastMoveAt ? <p className="text-xs text-muted-foreground">{["Changed", whenText(form.lastMoveAt)].join(" ")}</p> : null}
          </div>
          <dl className="grid min-w-0 flex-1 grid-cols-2 gap-x-6 gap-y-3 text-sm @[64rem]:grid-cols-3">
            {facts.map(([label, text]) => (
              <div key={label} className="min-w-0">
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="break-words text-foreground">{text}</dd>
              </div>
            ))}
          </dl>
          {form.photo?.id && form.id && !sample ? (
            <FileView className="w-full max-w-60 shrink-0" door={door} object="part" record={form.id} field="photo" value={{ id: form.photo.id }} />
          ) : null}
        </CardContent>
      </Card>

      {props.block ? (
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <Icon name="Lock" size={14} className="mt-0.5 shrink-0" />
          <span>{props.block}</span>
        </p>
      ) : null}

      <div className="grid min-w-0 items-start gap-4 @[64rem]:grid-cols-2">
        <StockCard key={["stock", props.version].join("-")} {...props} />
        <OrderCard {...props} />
      </div>
      <HistoryCard {...props} />
      {form.notes ? (
        <Card>
          <CardHeader><CardTitle>Notes</CardTitle></CardHeader>
          <CardContent><p className="whitespace-pre-line break-words text-sm text-foreground">{form.notes}</p></CardContent>
        </Card>
      ) : null}
      <FilesCard {...props} />
    </div>
  );
}

/** What the change does, in one line under the boxes, before the member saves it. */
function changeText(form: PartForm, draft: StockDraft): string {
  const typed = readQuantity(draft.quantity, form.unit, draft.kind === "count").value;
  if (typed === undefined) return draft.kind === "count" ? ["The app says", [quantityText(form.onHand, form.unit), "."].join("")].join(" ") : "";
  const { after, change } = moveStock(draft.kind, form.onHand, typed);
  if (draft.kind !== "count") return after < 0 ? "" : ["The stock becomes", [quantityText(after, form.unit), "."].join("")].join(" ");
  const says = ["The app says", [numberText(form.onHand), "."].join("")].join(" ");
  if (change === 0) return [says, "Your count is the same."].join(" ");
  return [says, "Your count is", numberText(Math.abs(change)), change > 0 ? "more, so the difference is" : "less, so the difference is", [signedText(change), "."].join("")].join(" ");
}

const EFFECTS: readonly { id: OrderEffect; label: string }[] = [
  { id: "part", label: "Take it off the order" },
  { id: "close", label: "Close the order" },
  { id: "leave", label: "Leave the order open" },
];

/** What the receipt does to the open order, in one line. */
function effectText(form: PartForm, draft: StockDraft): string {
  const ordered = quantityText(form.orderedQty ?? 0, form.unit);
  if (draft.order === "leave") return ["The order of", ordered, "stays as it is."].join(" ");
  if (draft.order === "close") return ["The order of", ordered, "closes, also when less arrived."].join(" ");
  const typed = readQuantity(draft.quantity, form.unit).value;
  if (typed === undefined) return [ordered, "are on order."].join(" ").replace(/^(1 \S+) are/, "$1 is");
  const left = orderLeft(form, typed, "part");
  return left === null ? "All of the order is here, so it closes." : [quantityText(left, form.unit), left === 1 ? "stays" : "stay", "on order."].join(" ");
}

/** Receive, Use and Count. Each one saves the stock and its line of the history in one write. */
function StockCard(props: ViewProps) {
  const { form, busy, canWrite, block, sample, onDraft } = props;
  const [draft, setDraft] = useState<StockDraft>({ kind: props.start, quantity: "", reason: "", order: "part" });
  const [tried, setTried] = useState(false);
  // A stored change must not go out twice, so its words leave the boxes. Words that the member typed after it stay.
  const { stored } = props;
  const [cleared, setCleared] = useState(stored?.n ?? 0);
  if (stored && stored.n !== cleared) {
    setCleared(stored.n);
    if (sameDraft(draft, stored.draft)) {
      setTried(false);
      setDraft({ kind: draft.kind, quantity: "", reason: "", order: "part" });
    }
  }
  const problems = tried ? stockProblems(form, draft) : {};
  // Use of more than the stock shows at once, because the member can act on it before the save.
  const now = stockProblems(form, draft);
  const tooMany = draft.kind === "out" && readQuantity(draft.quantity, form.unit).value !== undefined ? now.quantity : undefined;
  const quantityError = problems.quantity ?? tooMany;
  const typed = !!draft.quantity.trim() || !!draft.reason.trim();
  useEffect(() => {
    onDraft("stock", typed);
  }, [typed, onDraft]);
  useEffect(() => () => onDraft("stock", false), [onDraft]);
  const set = (change: Partial<StockDraft>) => setDraft((d) => ({ ...d, ...change }));
  const kind = moveOf(draft.kind);
  const unit = unitOf(form.unit);
  const reasonLabel = draft.kind === "out" ? "Job or customer" : draft.kind === "in" ? "Bill or note" : "Note";
  const line = changeText(form, draft);
  return (
    <Card role="region" aria-label="Change the stock">
      <CardHeader>
        <CardTitle>Change the stock</CardTitle>
        <CardDescription>{sample ? "On a sample, a change shows on this page only." : "Each change adds a line to the history, with your name."}</CardDescription>
      </CardHeader>
      <fieldset disabled={busy || !!block} className="m-0 min-w-0 border-0 p-0">
        <CardContent className="flex flex-col gap-3">
          {/* The words go with the kind: the job of a use is never the note of a count. The quantity stays. */}
          <Tabs variant="segmented" chrome="inline" dense activeTab={draft.kind} onTabChange={(id) => { setTried(false); set({ kind: id as MoveKind, reason: "" }); }}
            tabs={MOVES.map((m) => ({ id: m.id, label: m.label }))} />
          <div className="grid gap-3 @[32rem]:grid-cols-2">
            <Field id="s-quantity" label={[draft.kind === "count" ? "Counted" : "Quantity", ["(", unit.many, ")"].join("")].join(" ")} error={quantityError}>
              <Input id="s-quantity" inputMode="decimal" autoComplete="off" value={draft.quantity} onChange={(e) => set({ quantity: e.target.value })}
                {...errorProps("s-quantity", quantityError)} />
            </Field>
            <Field id="s-reason" label={reasonLabel} error={problems.reason} hint={draft.kind === "out" ? undefined : "Optional."}>
              <Input id="s-reason" autoComplete="off" value={draft.reason} onChange={(e) => set({ reason: e.target.value })}
                placeholder={draft.kind === "out" ? "Job 1184, Lotus Packaging" : draft.kind === "in" ? "Bill KB-771" : "Monthly count"} {...errorProps("s-reason", problems.reason)} />
            </Field>
          </div>
          {draft.kind === "in" && isOnOrder(form) ? (
            <Field id="s-order" label="The open order" hint={effectText(form, draft)}>
              <Select value={draft.order} disabled={busy || !!block} onValueChange={(v) => set({ order: v as OrderEffect })}>
                <SelectTrigger aria-label="The open order"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {EFFECTS.map((e) => <SelectItem key={e.id} value={e.id}>{e.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
          ) : null}
          {line && !quantityError ? <p role="status" className="text-sm text-foreground">{line}</p> : null}
        </CardContent>
        <CardFooter className="flex flex-wrap items-center justify-end gap-2">
          <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || !canWrite || !!block}
            onClick={() => { setTried(true); if (!Object.keys(now).length) props.onStock(draft); }}>
            {kind.verb}
          </Button>
        </CardFooter>
      </fieldset>
    </Card>
  );
}

/** The boxes of "Mark as ordered": how many, and the day that they should arrive. The page and the reorder list use it. */
export function OrderForm(props: {
  id: string; part: { unit: Unit; onHand: number; reorderAt: number | null; orderQty: number | null; orderedQty: number | null; expectedOn: string; unitCost: number | null };
  today: string; busy: boolean; canWrite: boolean; onSave: (draft: OrderDraft) => void; onClose: () => void; onDraft: (typed: boolean) => void;
}) {
  const { id, part, today, busy, canWrite, onDraft } = props;
  const open = isOnOrder(part);
  // Each box holds what the member typed, or null. A box that nobody typed in follows the part, so a receipt or another
  // member can never leave an old quantity in it. `seen` is the order that the member saw at the last key in the quantity box.
  const [typedIn, setTypedIn] = useState<{ quantity: string | null; expected: string | null; seen: number | null }>({ quantity: null, expected: null, seen: null });
  const now: OrderDraft = { quantity: String(open ? part.orderedQty : orderQuantity(part)), expected: open ? part.expectedOn : "" };
  const draft: OrderDraft = { quantity: typedIn.quantity ?? now.quantity, expected: typedIn.expected ?? now.expected };
  const moved = typedIn.quantity !== null && typedIn.seen !== part.orderedQty;
  const [tried, setTried] = useState(false);
  // An order that closes takes its form with it. Without this, the next save would open a new order.
  const wasOpen = useRef(open);
  const { onClose } = props;
  useEffect(() => {
    if (wasOpen.current && !open) onClose();
    wasOpen.current = open;
  }, [open, onClose]);
  const found = orderProblems(part, draft, today);
  const problems = tried ? found : {};
  const typed = draft.quantity !== now.quantity || draft.expected !== now.expected;
  useEffect(() => {
    onDraft(typed);
  }, [typed, onDraft]);
  useEffect(() => () => onDraft(false), [onDraft]);
  const quantity = readQuantity(draft.quantity, part.unit).value;
  const cost = quantity === undefined ? null : costOf(part.unitCost, quantity);
  const q = [id, "quantity"].join("-");
  const e = [id, "expected"].join("-");
  return (
    <fieldset disabled={busy} className="m-0 flex min-w-0 flex-col gap-3 border-0 p-0">
      <p className="text-xs text-muted-foreground">{NO_SEND}</p>
      <div className="grid gap-3 @[32rem]:grid-cols-2">
        <Field id={q} label={["Quantity to order", ["(", unitOf(part.unit).many, ")"].join("")].join(" ")} error={problems.quantity} hint={cost === null ? undefined : ["It costs", [rupees(cost), "."].join("")].join(" ")}>
          <Input id={q} inputMode="decimal" autoComplete="off" value={draft.quantity} onChange={(ev) => setTypedIn((d) => ({ ...d, quantity: ev.target.value, seen: part.orderedQty }))} {...errorProps(q, problems.quantity)} />
        </Field>
        <Field id={e} label="Expected on" error={problems.expected}>
          <Input id={e} type="date" min={today} value={draft.expected} onChange={(ev) => setTypedIn((d) => ({ ...d, expected: ev.target.value }))} {...errorProps(e, problems.expected)} />
        </Field>
      </div>
      {moved ? (
        <p role="status" className="text-sm text-foreground">
          {["The order changed after you typed the quantity.", open ? ["It is", quantityText(part.orderedQty ?? 0, part.unit), "now."].join(" ") : "Nothing is on order now.", "Check your quantity before you save."].join(" ")}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onClose}>Close without saving</Button>
        <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || !canWrite} onClick={() => { setTried(true); if (!Object.keys(found).length) props.onSave(draft); }}>
          {open ? "Save the order" : "Mark as ordered"}
        </Button>
      </div>
    </fieldset>
  );
}

/** The open order of the part, and the way to mark, change or cancel one. */
function OrderCard(props: ViewProps) {
  const { form, today, busy, canWrite, block, ordering, onOrdering, onDraft } = props;
  const [asking, setAsking] = useState(false);
  const onOrder = isOnOrder(form);
  const late = isLate(form, today);
  const off = busy || !canWrite || !!block;
  const [draftOf] = useState(() => (typed: boolean) => onDraft("order", typed));
  return (
    <Card role="region" aria-label="Order">
      <CardHeader>
        <CardTitle>Order</CardTitle>
        <CardDescription>
          {onOrder ? "A receipt takes its quantity off this order." : isLow(form) || isOut(form) ? "This part needs an order." : "Nothing is on order."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {onOrder ? (
          <div className="flex flex-col gap-0.5">
            <p className={late ? "text-sm font-medium text-destructive" : "text-sm text-foreground"}>{orderText(form, today)}</p>
            <p className="text-xs text-muted-foreground">
              {[form.orderedOn ? ["Ordered on", dayText(form.orderedOn)].join(" ") : "", late ? ["expected on", dayText(form.expectedOn)].join(" ") : ""].filter(Boolean).join(", ")}
            </p>
          </div>
        ) : null}
        {ordering && !block ? (
          <OrderForm id="o" part={form} today={today} busy={busy} canWrite={canWrite} onSave={props.onOrder} onClose={() => onOrdering(false)} onDraft={draftOf} />
        ) : asking && onOrder ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-foreground">{["Take the order of", quantityText(form.orderedQty ?? 0, form.unit), "off this part? The stock does not change, and the app tells the supplier nothing."].join(" ")}</p>
            <div className="flex flex-wrap gap-2">
              <Button variant="ghost" size="sm" disabled={busy} onClick={() => setAsking(false)}>Keep the order</Button>
              <Button variant="destructive" size="sm" disabled={off} onClick={() => { setAsking(false); props.onCancelOrder(); }}>Cancel the order</Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" icon={onOrder ? "Pencil" : "ShoppingCart"} disabled={off} onClick={() => { setAsking(false); onOrdering(true); }}>
              {onOrder ? "Change the order" : "Mark as ordered"}
            </Button>
            {onOrder ? <Button variant="ghost" size="sm" disabled={off} onClick={() => setAsking(true)}>Cancel the order</Button> : null}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/** Each change of the stock, the newest first. */
function HistoryCard({ form, busy, onOlder, loadingOlder }: ViewProps) {
  const shown = form.moves.length;
  const count = lineCount(form);
  const cut = count > shown;
  return (
    <Card>
      <CardHeader>
        <CardTitle>History</CardTitle>
        <CardDescription>
          {!shown && !cut ? "No change of the stock yet." : cut ? ["The newest", numberText(shown), "of", numberText(count), "changes show."].join(" ")
            : [numberText(shown), shown === 1 ? "change," : "changes,", "the newest first."].join(" ")}
        </CardDescription>
      </CardHeader>
      {shown ? (
        <CardContent>
          <ol className="flex flex-col divide-y divide-border" aria-label="History of the stock">
            {form.moves.map((m) => {
              const kind = moveOf(m.kind);
              return (
                <li key={m.key} className="flex items-start justify-between gap-3 py-2">
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className="flex flex-wrap items-center gap-2">
                      <Badge variant={kind.badge}>{kind.done}</Badge>
                      <span className="min-w-0 break-words text-sm text-foreground">{m.reason || "No note"}</span>
                    </span>
                    <span className="text-xs text-muted-foreground">{[m.author || "A member", whenText(m.movedAt)].filter(Boolean).join(" · ")}</span>
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-0.5">
                    <span className="text-sm font-medium tabular-nums text-foreground">{signedText(m.change)}</span>
                    <span className="text-xs tabular-nums text-muted-foreground">{["Stock", numberText(m.after)].join(" ")}</span>
                  </span>
                </li>
              );
            })}
          </ol>
        </CardContent>
      ) : null}
      {cut && onOlder ? (
        <CardFooter>
          <Button variant="secondary" size="sm" loading={loadingOlder} disabled={busy || loadingOlder} onClick={onOlder}>Show older changes</Button>
        </CardFooter>
      ) : null}
    </Card>
  );
}

/** The files of a saved part. Each one opens on a click, because each open reads the whole file. */
function FilesCard({ form, door, sample }: ViewProps) {
  const [shown, setShown] = useState<string | null>(null);
  if (sample || !form.files.length) return null;
  return (
    <Card>
      <CardHeader><CardTitle>Files</CardTitle></CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-2" aria-label="Files of the part">
          {form.files.map((f, i) => (
            <li key={f.key} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2">
              <div className="flex min-w-0 items-center gap-3">
                <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1 truncate text-sm text-foreground">{f.name || ["File", i + 1].join(" ")}</span>
                <Button variant="ghost" size="sm" aria-expanded={shown === f.key} onClick={() => setShown(shown === f.key ? null : f.key)}>{shown === f.key ? "Hide" : "Open"}</Button>
              </div>
              {shown === f.key && f.id && form.id ? <FileView door={door} object="part" record={form.id} field="files" value={{ id: f.id }} /> : null}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
