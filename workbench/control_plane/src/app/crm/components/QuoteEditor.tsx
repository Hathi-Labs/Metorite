"use client";

/**
 * One quote of a deal, open for change (CRX 10g-2, task 7295, crm_complete.md §16 10g).
 *
 * Interaction: a member searches a product by its SKU, picks it, sets the quantity and the
 * discount, adds a section or a note, fills the two addresses and presses "Save quote". The sum of
 * each line and the subtotal of the gateway then show.
 *
 * It draws the store of `lib/quoteStore.ts`, whose rules apply here. It stands in the place of the
 * Overview, with the save bar under its own scroller. So Save is never a long scroll away. In a
 * low window (`short:`) that bar leaves no room, so it scrolls with the form (`RecordSheet.tsx`).
 *
 * ⚠️ It never works out a sum. While the form is not saved, each old sum reads "Was ₹…" and the
 * totals say that a save updates them.
 *
 * Fence: `recordQuotes.live.test.tsx`.
 */

import { useEffect, useRef, useState, type ReactNode } from "react";

import Icon from "@/components/Icon";
import { useUndo } from "@/components/UndoProvider";
import UnsavedMark from "@/components/UnsavedMark";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import SaveMark, { type SaveMarkProps } from "@/components/ui/SaveMark";
import SearchPicker from "@/components/ui/SearchPicker";
import { SelectButton } from "@/components/ui/SelectButton";
import { useToast } from "@/components/ui/Toast";
import { failureWords } from "@/lib/failureWords";
import { mayLeave } from "@/lib/studio/useLeaveGuard";
import { IDLE_ACTION, useAction, type UseAction } from "@/lib/useAction";

import { TRY_AGAIN } from "../lib/api";
import { dateTime } from "../lib/format";
import type { CatalogProduct } from "../lib/prices";
import {
  dayText,
  findProducts,
  FULL,
  MAX_LINES,
  NEEDS_PRICE,
  PARTY_KEYS,
  PARTY_LABELS,
  productHit,
  PRODUCTS_LINK,
  SAVE_FOR_SUMS,
  STATE_OPTIONS,
  STATE_TONES,
  STATE_WORDS,
  sumText,
  TAX_LINE,
  type ItemLine,
  type PartyKey,
  type Quote,
} from "../lib/quotes";
import type { LineDraft, QuoteDraft, QuoteFormState, QuoteStore } from "../lib/quoteStore";
import type { DealQuotes } from "../lib/useDealQuotes";

/** How long the Undo of a dropped line or form stays on the screen. */
const UNDO_MS = 10_000;
const MOVED_ON = "Nothing was put back, because the quote changed after that.";
/** The border of a refused field, as on the Company details form. */
const REFUSED = "aria-invalid:border-destructive glass:aria-invalid:border-destructive";
const HEAD = "text-[10px] uppercase tracking-wide text-muted-foreground";
const LABEL = "text-[11px] text-muted-foreground";

/** Longer than the wait of `askBarClearance.ts`. */
const ROOM_MS = 350;
/** A small act in a line of words. 24 px is the least target size, and a rem gives 21 at compact density. */
const ACT = "min-h-[24px] text-[11px] underline";

/** A control of one line, for the focus after a move, an add or a remove. */
const spot = (key: string, part: "text" | "up" | "down" | "remove") => `[data-spot="${key}-${part}"]`;

/** What the mark beside Save shows. A refusal comes from the store, so another tab of the deal does not lose it. */
function markOf(state: QuoteFormState, action: UseAction, save: () => void): SaveMarkProps["action"] {
  if (state.refusal && !state.saving) {
    return { ...IDLE_ACTION, phase: "failed", error: state.refusalText, retry: state.refusal === "fault" ? save : null };
  }
  if (state.saving && action.phase !== "running") return { ...IDLE_ACTION, phase: "running", pending: true };
  return action.phase === "failed" ? IDLE_ACTION : action;
}

export default function QuoteEditor({ quotes }: { quotes: DealQuotes }) {
  const { store, state, dirty } = quotes;
  const box = useRef<HTMLDivElement>(null);
  const loaded = state.saved !== null && state.draft !== null;
  // The button that opened the quote is gone, so the title takes the focus.
  useEffect(() => {
    box.current?.querySelector<HTMLElement>("[data-quote-title]")?.focus();
  }, [loaded]);
  // A refused save moves the focus to the place that needs a correction.
  const seen = useRef(state.invalidCount);
  useEffect(() => {
    if (state.invalidCount === seen.current) return;
    seen.current = state.invalidCount;
    box.current?.querySelector<HTMLElement>('[aria-invalid="true"], [data-quote-refused]')?.focus();
  }, [state.invalidCount]);

  const back = (
    <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={() => mayLeave(dirty) && store.close()}>
      All quotes
    </Button>
  );
  return (
    <div ref={box} data-quote-editor="" className="flex min-h-0 flex-1 flex-col short:flex-none">
      {state.saved && state.draft ? (
        <QuoteForm store={store} state={state} saved={state.saved} draft={state.draft} dirty={dirty} back={back} />
      ) : (
        <div className="space-y-3 px-4 py-3">
          {back}
          {state.openFailed ? (
            <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
              <span className="min-w-0 break-words">{state.openFailed}</span>
              <Button variant="secondary" size="sm" onClick={() => state.openId && void store.open(state.openId)}>
                Try again
              </Button>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground" role="status">
              Loading the quote…
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function QuoteForm({ store, state, saved, draft, dirty, back }: {
  store: QuoteStore;
  state: QuoteFormState;
  saved: Quote;
  draft: QuoteDraft;
  dirty: boolean;
  back: ReactNode;
}) {
  const action = useAction();
  const toast = useToast();
  const { record, undoEntry } = useUndo();
  const box = useRef<HTMLDivElement>(null);
  /** The words for a screen reader after an add or a move. */
  const [said, setSaid] = useState("");
  /** The control that takes the focus after the next draw: a new line, or a line that moved. */
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    if (focusNext.current === null) return;
    box.current?.querySelector<HTMLElement>(focusNext.current)?.focus();
    focusNext.current = null;
  }, [draft.lines]);
  const conflictBox = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const fromBox = useRef(false);
  /**
   * Save turns off while it runs, and a button that turns off drops the focus to the page. So the
   * focus goes to the mark beside it, as its own buttons do (`SaveMark.tsx`). Its live region says
   * the result.
   */
  const focusMark = () => bar.current?.querySelector<HTMLElement>("[data-save-mark]")?.focus();
  const { conflict, errors } = state;
  useEffect(() => {
    if (conflict) conflictBox.current?.focus();
    // "Keep what I typed" goes away with its box.
    else if (fromBox.current) focusMark();
    fromBox.current = false;
    if (!conflict) return;
    // The box can turn the card into one scroller, and the room above the Ask bar comes a moment
    // later (`askBarClearance.ts`). So the box comes into view once more after that.
    const later = setTimeout(() => conflictBox.current?.scrollIntoView({ block: "nearest" }), ROOM_MS);
    return () => clearTimeout(later);
  }, [conflict]);

  // The words of a refusal come after the press, and in a low window they grow under the fold. The
  // focus stays where it is. A refused field has its own words, and the focus goes to it.
  const { refusal, refusalText } = state;
  useEffect(() => {
    if (refusalText && refusal !== "invalid" && refusal !== "conflict") bar.current?.scrollIntoView({ block: "nearest" });
  }, [refusal, refusalText]);

  // The Undo of this form goes away with it: it never changes a quote off the screen.
  const offered = useRef(new Set<string>());
  useEffect(() => {
    const keys = offered.current;
    return () => {
      for (const key of keys) toast.dismiss(key);
      keys.clear();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- on unmount only
  }, []);
  const offerUndo = (name: string, title: string, label: string, back: () => boolean) => {
    const key = `crm-quote:${name}`;
    offered.current.add(key);
    const undo = () => {
      if (!offered.current.has(key)) return;
      if (back()) toast.dismiss(key);
      else toast.show({ key, variant: "error", title: MOVED_ON });
    };
    const entry = { label, undo, redo: () => {} };
    record(entry);
    toast.show({ key, title, timeout: UNDO_MS, action: { label: "Undo", onClick: () => void undoEntry(entry).catch(() => {}) } });
  };

  const save = () => void action.run({ write: store.save });
  const stored = new Map(saved.lines.map((l) => [l.id, l]));
  const full = draft.lines.length >= MAX_LINES;
  /** The products of the last search, because a pick gives an id and a name only. */
  const found = useRef(new Map<string, CatalogProduct>());

  const addText = (kind: "section" | "note") => {
    const key = store.addText(kind);
    if (!key) return;
    focusNext.current = spot(key, "text");
    setSaid(`Added a ${kind} as line ${draft.lines.length + 1}.`);
  };
  const move = (line: LineDraft, at: number, step: 1 | -1) => {
    const to = at + step;
    // The button at the end of the list turns off, so the other one takes the focus.
    const last = to === 0 || to === draft.lines.length - 1;
    const down = last ? step === -1 : step === 1;
    focusNext.current = spot(line.key, down ? "down" : "up");
    store.move(line.key, step);
    setSaid(`Moved to line ${to + 1} of ${draft.lines.length}.`);
  };
  const remove = (line: LineDraft, at: number) => {
    const name = lineName(line);
    const next = draft.lines[at + 1] ?? draft.lines[at - 1];
    focusNext.current = next ? spot(next.key, "remove") : "[data-quote-title]";
    offerUndo(line.key, `Removed ${name}`, `removed ${name}`, store.remove(line.key));
  };

  return (
    <>
      <div ref={box} className="@container min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-3 short:flex-none short:overflow-visible">
        <p className="sr-only" role="status">
          {said}
        </p>
        <div className="space-y-2">
          <div className="-ml-2">{back}</div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 tabIndex={-1} data-quote-title="" className="cc-link rounded text-sm font-semibold text-foreground outline-none">
              Quote, version {saved.version}
            </h3>
            {/* The state is of the saved quote, so it hides with the old sums. */}
            {dirty ? null : (
              <Badge tone={STATE_TONES[saved.state]} size="sm">
                {STATE_WORDS[saved.state]}
              </Badge>
            )}
            <span className="ml-auto text-xs text-muted-foreground">Prices in {saved.currency}</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field id="quote-date" label="Date of the quote" error={errors.quote_date}>
            {(p) => <Input {...p} type="date" value={draft.quote_date} onChange={(e) => store.setDay("quote_date", e.target.value)} />}
          </Field>
          <Field id="quote-until" label="Valid until" error={errors.valid_until}>
            {(p) => (
              <Input
                {...p}
                type="date"
                min={draft.quote_date || undefined}
                value={draft.valid_until}
                onChange={(e) => store.setDay("valid_until", e.target.value)}
              />
            )}
          </Field>
        </div>

        <section aria-labelledby="quote-lines" className="space-y-2">
          <h4 id="quote-lines" className={HEAD}>
            Products
          </h4>
          {draft.lines.length === 0 ? (
            <p className="text-xs text-muted-foreground">No products yet. Search one below to add it.</p>
          ) : (
            <ol className="space-y-2">
              {draft.lines.map((line, n) => (
                <Line
                  key={line.key}
                  line={line}
                  at={n}
                  count={draft.lines.length}
                  stored={line.id === null ? undefined : stored.get(line.id)}
                  currency={saved.currency}
                  dirty={dirty}
                  errors={errors}
                  store={store}
                  onMove={(step) => move(line, n, step)}
                  onRemove={() => remove(line, n)}
                />
              ))}
            </ol>
          )}
          {errors.lines ? (
            <p role="alert" tabIndex={-1} data-quote-refused="" className="rounded text-xs text-destructive outline-none focus-visible:ring-2 focus-visible:ring-ring">
              {errors.lines}
            </p>
          ) : null}
          <div className="space-y-2 pt-1">
            {full ? (
              <p className="text-xs text-muted-foreground">{FULL}</p>
            ) : (
              <SearchPicker
                label="Product"
                aria-label="Add a product. Search by SKU"
                placeholder="Add a product by its SKU…"
                search={async (q) => {
                  const products = await findProducts(q);
                  for (const p of products) found.current.set(p.id, p);
                  return products.map(productHit);
                }}
                searchEmpty
                openOnFocus={false}
                icon="Package"
                value={null}
                errorText={(error) => failureWords(error, TRY_AGAIN)}
                onChange={(hit) => {
                  const product = hit && found.current.get(hit.id);
                  if (product && store.addItem(product)) setSaid(`Added ${hit.name} as line ${draft.lines.length + 1}.`);
                }}
              />
            )}
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" icon="Heading" disabled={full} onClick={() => addText("section")}>
                Add a section
              </Button>
              <Button variant="secondary" size="sm" icon="StickyNote" disabled={full} onClick={() => addText("note")}>
                Add a note
              </Button>
            </div>
          </div>
        </section>

        <Totals saved={saved} dirty={dirty} />

        <PartyFields side="bill_to" title="Invoice address" draft={draft} errors={errors} store={store} />
        <PartyFields side="ship_to" title="Delivery address" draft={draft} errors={errors} store={store} />
      </div>

      {/* `pb-askbar` keeps Save above the floating Ask bar, as the footer of the form editor does. In a
          low window the page scroller gets that room from `askBarClearance.ts`. */}
      <div ref={bar} className="pb-askbar shrink-0 scroll-mb-[var(--askbar-extra,0px)] short:pb-3! border-t border-border bg-background px-4 py-3 glass:bg-card">
        {conflict ? (
          <div
            ref={conflictBox}
            tabIndex={-1}
            role="alert"
            data-quote-conflict=""
            className="flex max-h-[45dvh] flex-col gap-3 overflow-y-auto scroll-mb-[var(--askbar-extra,0px)] short:max-h-none rounded-lg border border-warning/40 bg-warning/10 p-3 outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <div className="flex items-start gap-2 text-xs text-foreground">
              <Icon name="AlertTriangle" size={14} className="mt-0.5 shrink-0 text-warning" />
              <div className="min-w-0 flex-1 space-y-1 break-words">
                <p className="font-semibold">{conflict.mine ? "You changed this quote in another place" : "Somebody else changed this quote"}</p>
                <p>
                  {conflict.mine ? "You" : conflict.current.updated_by ?? "Another member"} saved it on{" "}
                  {dateTime(conflict.current.updated_at)}. What you typed here is still here, and it is not saved.
                </p>
                <p>If you keep what you typed, it replaces all of that version.</p>
                {conflict.gone > 0 ? (
                  <p>
                    That version does not have {conflict.gone === 1 ? "1 line" : `${conflict.gone} lines`} that you still have here. A product among
                    them comes back with the price of today.
                  </p>
                ) : null}
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                onClick={() => {
                  fromBox.current = true;
                  void action.run({ write: store.keepMine });
                }}
              >
                Keep what I typed and save
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  offerUndo("theirs", "The quote shows the saved version now", "used the saved version", store.takeTheirs());
                  box.current?.querySelector<HTMLElement>("[data-quote-title]")?.focus();
                }}
              >
                Use the saved version
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Button
              disabled={!dirty || state.saving}
              onClick={() => {
                save();
                focusMark();
              }}
            >
              Save quote
            </Button>
            <SaveMark action={markOf(state, action, save)} className="w-auto min-w-0" />
            {dirty ? (
              <span className="ml-auto">
                <UnsavedMark label />
              </span>
            ) : null}
          </div>
        )}
      </div>
    </>
  );
}

type FieldProps = { id: string; className: string; "aria-invalid"?: true; "aria-describedby"?: string };

function Note({ id, words }: { id: string; words?: string }) {
  return words ? (
    <p id={`${id}-note`} className="break-words text-xs text-destructive">
      {words}
    </p>
  ) : null;
}

/** A label, its control and the message of the gateway under it. */
function Field({ id, label, error, noteBelow = false, className = "", children }: {
  id: string;
  label: string;
  error?: string;
  /** The caller draws the `Note` itself, under the whole row, because this field is narrow. */
  noteBelow?: boolean;
  className?: string;
  children: (props: FieldProps) => ReactNode;
}) {
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${className}`}>
      <label htmlFor={id} className={LABEL}>
        {label}
      </label>
      {children({ id, className: REFUSED, "aria-invalid": error ? true : undefined, "aria-describedby": error ? `${id}-note` : undefined })}
      {noteBelow ? null : <Note id={id} words={error} />}
    </div>
  );
}

/** What a line is, for a button and a toast. */
export function lineName(line: LineDraft): string {
  if (line.kind === "item") return line.name || line.sku || "the product";
  return line.text.trim().split("\n")[0].slice(0, 60) || `the ${line.kind}`;
}

function Line({ line, at, count, stored, currency, dirty, errors, store, onMove, onRemove }: {
  line: LineDraft;
  at: number;
  count: number;
  /** The line as the gateway holds it. Absent for a new line. */
  stored?: Quote["lines"][number];
  currency: string;
  dirty: boolean;
  errors: Record<string, string>;
  store: QuoteStore;
  onMove: (step: 1 | -1) => void;
  onRemove: () => void;
}) {
  const name = lineName(line);
  const id = (part: string) => `quote-${line.key}-${part}`;
  const error = errors[`${line.key}.line`];
  const acts = (
    <span className="-mr-1 flex shrink-0 items-center">
      <Button variant="ghost" size="icon-sm" icon="ChevronUp" data-spot={`${line.key}-up`} aria-label={`Move ${name} up`} title="Move up" disabled={at === 0} onClick={() => onMove(-1)} />
      <Button variant="ghost" size="icon-sm" icon="ChevronDown" data-spot={`${line.key}-down`} aria-label={`Move ${name} down`} title="Move down" disabled={at === count - 1} onClick={() => onMove(1)} />
      <Button variant="ghost" size="icon-sm" icon="Trash2" data-spot={`${line.key}-remove`} aria-label={`Remove ${name}`} title="Remove this line" onClick={onRemove} />
    </span>
  );
  const refused = error ? (
    <p role="alert" tabIndex={-1} data-quote-refused="" className="break-words rounded text-xs text-destructive outline-none focus-visible:ring-2 focus-visible:ring-ring">
      {error}
    </p>
  ) : null;

  if (line.kind !== "item") {
    const word = line.kind === "section" ? "Section" : "Note";
    const set = (text: string) => store.setLine(line.key, { text });
    return (
      <li data-line={line.key} className={`rounded-lg border p-3 ${line.kind === "section" ? "border-border bg-secondary/50" : "border-border"}`}>
        <div className="flex items-end justify-between gap-2">
          <label htmlFor={id("text")} className={`${LABEL} pb-1.5`}>
            {word}
          </label>
          {acts}
        </div>
        <Field id={id("text")} label="" error={errors[`${line.key}.text`]} className="[&>label]:hidden">
          {(p) =>
            line.kind === "section" ? (
              <Input {...p} data-spot={`${line.key}-text`} placeholder="Such as: Machines" value={line.text} onChange={(e) => set(e.target.value)} />
            ) : (
              <Textarea {...p} data-spot={`${line.key}-text`} rows={2} placeholder="Such as: Installation is included." value={line.text} onChange={(e) => set(e.target.value)} />
            )
          }
        </Field>
        {refused}
      </li>
    );
  }

  const item = stored?.kind === "item" ? stored : null;
  return (
    <li data-line={line.key} className="space-y-2 rounded-lg border border-border p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 pt-0.5">
          <p className="break-words text-xs font-medium text-foreground">{line.name || line.sku}</p>
          <p className="break-words text-[11px] text-muted-foreground">
            {[line.sku, item?.hsn_sac ? `HSN ${item.hsn_sac}` : ""].filter(Boolean).join(" · ")}
          </p>
        </div>
        {acts}
      </div>
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <Field id={id("qty")} label={line.unit ? `Quantity (${line.unit})` : "Quantity"} error={errors[`${line.key}.qty`]} noteBelow className="min-w-24 flex-1 basis-24">
          {(p) => (
            <Input
              {...p}
              aria-label={`Quantity of ${name}${line.unit ? `, in ${line.unit}` : ""}`}
              inputMode="decimal"
              autoComplete="off"
              value={line.qty}
              onChange={(e) => store.setLine(line.key, { qty: e.target.value })}
            />
          )}
        </Field>
        <Field id={id("discount")} label="Discount %" error={errors[`${line.key}.discount`]} noteBelow className="min-w-24 flex-1 basis-24">
          {(p) => (
            <Input
              {...p}
              aria-label={`Discount on ${name}, in percent`}
              inputMode="decimal"
              autoComplete="off"
              placeholder="0"
              value={line.discount}
              onChange={(e) => store.setLine(line.key, { discount: e.target.value })}
            />
          )}
        </Field>
        <div className="min-w-24 flex-1 basis-24 text-right">
          <p className={LABEL}>Sum</p>
          <LineSum item={item} currency={currency} dirty={dirty} />
        </div>
      </div>
      <Note id={id("qty")} words={errors[`${line.key}.qty`]} />
      <Note id={id("discount")} words={errors[`${line.key}.discount`]} />
      <PriceLine line={line} item={item} currency={currency} onToday={(today) => store.setLine(line.key, { today })} name={name} />
      {refused}
    </li>
  );
}

function LineSum({ item, currency, dirty }: { item: ItemLine | null; currency: string; dirty: boolean }) {
  const box = "break-words pt-2 text-xs tabular-nums";
  if (!item) return <p className={`${box} text-muted-foreground`}>After you save</p>;
  if (item.amount === null) return <p className={`${box} text-muted-foreground`}>Waits for a price</p>;
  const amount = sumText(item.amount, currency);
  return dirty ? (
    <p className={`${box} text-muted-foreground`}>Was {amount}</p>
  ) : (
    <p className={`${box} font-medium text-foreground`}>{amount}</p>
  );
}

/** Where the price of a line comes from, and the one act that changes it. */
function PriceLine({ line, item, currency, name, onToday }: {
  line: LineDraft;
  item: ItemLine | null;
  currency: string;
  name: string;
  onToday: (today: boolean) => void;
}) {
  if (!item) return <p className="text-[11px] text-muted-foreground">The price of today comes in when you save.</p>;
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
      {item.needs_price ? (
        <p className="min-w-0 flex-1 basis-48 break-words">
          <span className="font-medium text-warning">{NEEDS_PRICE}.</span> Add one in {currency} in{" "}
          {/* A new tab, so the unsaved lines stay here. crm-link-external: it opens beside this page. */}
          <a href={PRODUCTS_LINK} target="_blank" rel="noopener" className="cc-link rounded text-primary underline underline-offset-2">
            Products
          </a>
          . Then press &quot;Use today&apos;s price&quot; and save.
        </p>
      ) : (
        <p className="min-w-0 break-words tabular-nums">
          {sumText(item.price, currency)} for one · Price of {dayText(item.price_day)}
        </p>
      )}
      {line.today ? (
        <span className="flex flex-wrap items-center gap-x-2">
          <span className="text-foreground">Today&apos;s price comes in when you save.</span>
          <Button variant="text" size="none" className={ACT} aria-label={`Do not use today's price for ${name}`} onClick={() => onToday(false)}>
            Cancel
          </Button>
        </span>
      ) : (
        <Button variant="text" size="none" className={ACT} aria-label={`Use today's price for ${name}`} onClick={() => onToday(true)}>
          Use today&apos;s price
        </Button>
      )}
    </div>
  );
}

function Totals({ saved, dirty }: { saved: Quote; dirty: boolean }) {
  const sum = sumText(saved.subtotal, saved.currency);
  // The state is of the saved quote, so an unsaved line never reads as "No products yet".
  const words = dirty ? "After you save" : saved.state === "needs_price" ? "Waits for a price" : "No products yet";
  return (
    <section aria-label="Totals" data-quote-totals="" className="space-y-1 border-t border-border pt-3">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-xs font-medium text-foreground">Subtotal</span>
        <span
          className={`break-words text-right tabular-nums ${dirty || saved.subtotal === null ? "text-xs text-muted-foreground" : "text-sm font-semibold text-foreground"}`}
        >
          {saved.subtotal !== null ? (dirty ? `Was ${sum}` : sum) : words}
        </span>
      </div>
      <p className="text-right text-[11px] text-muted-foreground">{TAX_LINE}</p>
      {dirty ? <p className="text-xs text-warning">{SAVE_FOR_SUMS}</p> : null}
    </section>
  );
}

function PartyFields({ side, title, draft, errors, store }: {
  side: "bill_to" | "ship_to";
  title: string;
  draft: QuoteDraft;
  errors: Record<string, string>;
  store: QuoteStore;
}) {
  const values = draft[side];
  const set = (name: PartyKey) => (value: string) => store.setParty(side, name, value);
  return (
    <fieldset className="min-w-0 space-y-2 border-t border-border pt-3">
      <legend className="sr-only">{title}</legend>
      <h4 aria-hidden className={HEAD}>
        {title}
      </h4>
      <div className="grid grid-cols-2 gap-3">
        {PARTY_KEYS.map((name) => {
          const id = `quote-${side}-${name}`;
          const wide = name === "name" || name === "address" || name === "gstin";
          return (
            <Field key={name} id={id} label={PARTY_LABELS[name]} error={errors[`${side}.${name}`]} className={wide ? "col-span-2" : ""}>
              {(p) =>
                name === "state_code" ? (
                  <SelectButton
                    id={p.id}
                    describedBy={p["aria-describedby"]}
                    invalid={p["aria-invalid"]}
                    label={PARTY_LABELS[name]}
                    value={values[name]}
                    options={STATE_OPTIONS}
                    onChange={set(name)}
                    filterAbove={10}
                    containFocus
                    nameHasValue
                    widthClass="w-full"
                    className={`h-8 glass:h-8 ${REFUSED}`}
                  />
                ) : name === "address" ? (
                  <Textarea {...p} rows={3} value={values[name]} onChange={(e) => set(name)(e.target.value)} />
                ) : (
                  <Input {...p} autoComplete="off" spellCheck={name === "gstin" ? false : undefined} value={values[name]} onChange={(e) => set(name)(e.target.value)} />
                )
              }
            </Field>
          );
        })}
      </div>
    </fieldset>
  );
}
