"use client";

/**
 * The next version of a quote, and a copy to another deal (CRX 10g-5, task 7298, crm_complete.md §16 10g).
 *
 * Interaction: a member opens a quote, presses "Make the next version" and sees what changed in
 * Products since that quote, old and new side by side. The member picks the new prices or the old
 * ones, and lands in the next version. The old version then says which one takes its place.
 *
 * It draws the store of `lib/quoteNext.ts`, whose rules apply here. ⚠️ It never works out a price or
 * a sum: both sides are texts of the gateway.
 *
 * Fence: `recordQuotes.live.test.tsx`.
 */

import { useRef, useState, useSyncExternalStore, type ReactNode } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import SearchPicker from "@/components/ui/SearchPicker";
import { failureWords } from "@/lib/failureWords";
import { mayLeave } from "@/lib/studio/useLeaveGuard";

import { TRY_AGAIN } from "../lib/api";
import {
  createNextStore,
  differences,
  findDeals,
  NEXT_SAVE_FIRST,
  type Difference,
  type NextState,
  type NextStore,
} from "../lib/quoteNext";
import { dayText, gstText, NO_PRICE, ONLY_OPTIONAL, OPTIONAL, sumText, TAX_LINE, TERM_KEYS, TERM_LABELS, type Changed, type DraftSide, type NextDraft, type Quote } from "../lib/quotes";
import type { QuoteStore } from "../lib/quoteStore";
import { SAVE_TEMPLATE_FIRST } from "../lib/quoteTemplates";
import { recordHref } from "../lib/recordTasks";
import { SaveTemplate } from "./QuoteTemplates";

const HEAD = "text-[10px] uppercase tracking-wide text-muted-foreground";

/** The acts of an open quote that make another one. `off`: a save or a download runs. */
export default function QuoteNext({ store, quote, dirty, off }: { store: QuoteStore; quote: Quote; dirty: boolean; off: boolean }) {
  const [next] = useState(() =>
    createNextStore(quote.id, {
      arrived: (made) => store.arrive(made, quote.id),
      copied: store.reread,
      // It reads the quote again, which then names the version that took its place.
      replaced: () => void store.loadNew(),
    }),
  );
  const state = useSyncExternalStore(next.subscribe, next.get, next.get);
  /** Why the press did nothing, while the quote has unsaved changes. */
  const [asked, setAsked] = useState("");
  const press = (kind: "next" | "copy") => {
    setAsked(dirty ? NEXT_SAVE_FIRST : "");
    if (!dirty) next.start(kind);
  };
  const newer = quote.replaced_by;
  const { copied } = state;
  return (
    <div className="space-y-1" data-quote-next="">
      <div className="flex flex-wrap items-center gap-2">
        {newer ? (
          <Button variant="secondary" size="sm" onClick={() => mayLeave(dirty) && void store.open(newer.id, undefined, newer.version)}>
            Open version {newer.version}
          </Button>
        ) : (
          <Button variant="secondary" size="sm" icon="CopyPlus" disabled={off} onClick={() => press("next")}>
            Make the next version
          </Button>
        )}
        <Button variant="ghost" size="sm" icon="Copy" disabled={off} onClick={() => press("copy")}>
          Copy to a deal
        </Button>
        <SaveTemplate quote={quote} dirty={dirty} off={off} onDirty={() => setAsked(SAVE_TEMPLATE_FIRST)} />
      </div>
      <p role="alert" className={asked && dirty ? "text-xs text-destructive" : "sr-only"}>
        {dirty ? asked : null}
      </p>
      {/* A lost answer outlives the dialog, so the member does not start over. */}
      <p role="alert" className={state.kind === null && state.words ? "break-words text-xs text-destructive" : "sr-only"}>
        {state.kind === null ? state.words : null}
      </p>
      <p role="status" className={copied ? "break-words text-xs text-foreground" : "sr-only"}>
        {copied ? (
          <>
            {copied.earlier ? (
              <>
                Your earlier press made version {copied.version} on <bdi>{copied.deal.name}</bdi>. Changes after that press are not in it.
              </>
            ) : (
              <>
                Copied to <bdi>{copied.deal.name}</bdi> as version {copied.version}.
              </>
            )}{" "}
            {/* A new tab, so this deal stays here. crm-link-external: it opens beside this page. */}
            <a href={recordHref("deals", copied.deal.id)} target="_blank" rel="noopener" className="cc-link rounded text-primary underline underline-offset-2">
              Open that deal
            </a>
          </>
        ) : null}
      </p>
      <NextDialog next={next} state={state} quote={quote} />
    </div>
  );
}

function NextDialog({ next, state, quote }: { next: NextStore; state: NextState; quote: Quote }) {
  const { kind, busy, draft, words, again, deal } = state;
  const copy = kind === "copy";
  const box = useRef<HTMLDivElement>(null);
  return (
    <Modal
      open={kind !== null}
      onClose={next.close}
      title={copy ? `Copy version ${quote.version} to another deal` : "Make the next version"}
      description={
        copy
          ? "The products, the discounts and the notes go along. Read the notes in the copy: one can name this customer. The addresses, the dates and the terms of this quote stay here."
          : `Version ${quote.version} stays as it is. Nobody can change it while the new version is there.`
      }
      size="xl"
      // A copy starts with the deal, so the member types at once. True: the first control.
      initialFocus={() => (copy ? box.current?.querySelector("input") : null) ?? true}
    >
      <div ref={box} className="flex min-h-0 flex-col gap-4 overflow-y-auto px-5 py-4" data-quote-next-dialog="">
        {copy ? (
          <SearchPicker
            label="Deal"
            aria-label="The deal that gets the copy"
            placeholder="Search a deal by its name…"
            search={(q) => findDeals(q, quote.deal_id)}
            icon="Handshake"
            value={deal}
            clearable
            disabled={busy === "make"}
            errorText={(error) => failureWords(error, TRY_AGAIN)}
            onChange={next.pick}
          />
        ) : null}
        <p role="alert" className={words ? "break-words text-xs text-destructive" : "sr-only"}>
          {words}
        </p>
        <p role="status" className={busy === "look" ? "text-xs text-muted-foreground" : "sr-only"}>
          {busy === "look" ? "Comparing the prices with today…" : null}
        </p>
        {draft ? <Compare draft={draft} copy={copy} taxed={Boolean(quote.tax?.total)} /> : null}
        <div className="flex flex-wrap items-center gap-2">
          {draft ? <Answers next={next} state={state} draft={draft} copy={copy} /> : null}
          {again ? (
            <Button size="sm" onClick={() => void next.again()}>
              Try again
            </Button>
          ) : null}
          <Button variant="ghost" size="sm" disabled={busy === "make"} onClick={next.close}>
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function Answers({ next, state, draft, copy }: { next: NextStore; state: NextState; draft: NextDraft; copy: boolean }) {
  const running = state.busy === "make";
  // It stays on while the quote is made, so it keeps the focus. The store takes one press.
  if (!draft.asks) {
    return (
      <Button size="sm" aria-busy={running || undefined} onClick={() => void next.make("new")}>
        {running ? "Making it…" : copy ? "Make the copy" : `Make version ${draft.version}`}
      </Button>
    );
  }
  // The answer decides each value of the line, so the words name more than the price.
  const what = draft.notes.some((n) => n.changed.some((c) => c !== "price")) ? "prices and details" : "prices";
  return (
    <>
      <Button size="sm" aria-busy={running || undefined} onClick={() => void next.make("new")}>
        {running ? "Making it…" : `Use the new ${what}`}
      </Button>
      <Button size="sm" variant="secondary" onClick={() => void next.make("old")}>
        Keep the old {what}
      </Button>
    </>
  );
}

/** *taxed*: the open quote has a GST sum. */
function Compare({ draft, copy, taxed }: { draft: NextDraft; copy: boolean; taxed: boolean }) {
  const rows = differences(draft);
  const items = draft.old.lines.filter((l) => l.kind === "item").length;
  const same = items - rows.length;
  const { quote_date, valid_until } = draft.new;
  const own = TERM_KEYS.filter((name) => draft.new.terms?.[name]);
  return (
    <div className="space-y-3">
      {draft.ended ? (
        <p className="flex items-start gap-2 text-xs text-foreground" data-quote-ended="">
          <Icon name="AlertTriangle" size={14} className="mt-0.5 shrink-0 text-warning" />
          <span className="min-w-0 break-words">
            The last day, {dayText(draft.ended)}, is past. The new version has the date {dayText(quote_date)}
            {valid_until ? ` and is valid until ${dayText(valid_until)}.` : ", and no last day."} You can change both.
          </span>
        </p>
      ) : null}
      {rows.length === 0 ? (
        <p className="text-xs text-foreground">{items === 0 ? "It has no products to compare." : "The prices and details of this quote are the same today."}{draft.new.tax?.total ? ` The total with tax is ${withTax(draft.new)}.` : taxed ? " The new one has no GST sum today." : ""}</p>
      ) : (
        <>
          <p className="text-xs text-foreground">
            {rows.length === 1 ? "1 product is" : `${rows.length} products are`} not as in the old quote. Which values does {copy ? "the copy" : `version ${draft.version}`} take?
          </p>
          <ul className="space-y-2">
            {rows.map((row) => (
              <Row key={row.at} row={row} old={draft.old} now={draft.new} />
            ))}
          </ul>
          {same > 0 ? <p className="text-[11px] text-muted-foreground">{same === 1 ? "1 other product stays the same." : `${same} other products stay the same.`}</p> : null}
          <Sides
            label="Subtotal"
            old={subtotalOf(draft.old, NO_PRICE)}
            now={subtotalOf(draft.new, "Waits for a price")}
          />
          {draft.old.tax?.total || draft.new.tax?.total ? (
            <>
              <Sides label="Total with tax" old={withTax(draft.old)} now={withTax(draft.new)} />
              <p className="text-[11px] text-muted-foreground">Both totals use the GST of today.</p>
            </>
          ) : null}
          {rows.some((r) => r.changed.includes("price")) ? (
            <p className="text-[11px] text-muted-foreground">An old price stays marked as old in the new quote. The customer does not see the mark.</p>
          ) : null}
        </>
      )}
      {own.length > 0 ? (
        <div className="space-y-2 border-t border-border pt-3 text-xs" data-quote-terms="">
          <p className="text-foreground">These terms of the quote go along:</p>
          <dl className="space-y-2">
            {own.map((name) => (
              <div key={name} className="min-w-0">
                <dt className="text-[11px] text-muted-foreground">{TERM_LABELS[name]}</dt>
                <dd className="whitespace-pre-line break-words text-foreground">{draft.new.terms![name]}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
    </div>
  );
}

/** With optional products only, the gateway gives no subtotal, and each of them can have its price. */
const subtotalOf = (side: DraftSide, none: string) =>
  sumText(side.subtotal, side.currency) || (side.state === "empty" && side.lines.some((l) => l.kind === "item") ? ONLY_OPTIONAL : none);

const withTax = (side: DraftSide) => (side.tax?.total ? sumText(side.tax.total, side.currency) : TAX_LINE);

const LABELS: Record<Changed, string> = { price: "Price for one", name: "Name", sku: "SKU", unit: "Unit", hsn_sac: "HSN", gst_bp: "GST rate" };

function Row({ row, old, now }: { row: Difference; old: DraftSide; now: DraftSide }) {
  const value = (side: "old" | "now", what: Changed) => {
    const line = row[side];
    if (what === "price") return sumText(line.price, (side === "old" ? old : now).currency) || NO_PRICE;
    if (what === "gst_bp") return gstText(line.gst_bp) || "None";
    return line[what] || "None";
  };
  return (
    <li className="space-y-2 rounded-lg border border-border p-3" data-quote-differs="">
      {/* `bdi` and a line of its own: a mark in a name cannot turn the quantity. */}
      <div className="text-xs">
        <p className="break-words font-medium text-foreground">
          <bdi>{row.name}</bdi>
          {row.old.optional ? (
            <Badge tone="info" size="xs" className="ml-2">
              {OPTIONAL}
            </Badge>
          ) : null}
        </p>
        <p className="break-words text-muted-foreground">
          {row.old.qty} <bdi>{row.old.unit}</bdi>
        </p>
      </div>
      {row.gone ? <p className="break-words text-xs text-warning">This product is not in your Products now. With the new prices, it has no price.</p> : null}
      {!row.gone && row.now.price === null && row.changed.includes("price") ? (
        <p className="break-words text-xs text-warning">Products has no price in {now.currency} for it today.</p>
      ) : null}
      {row.changed.map((what) => (
        <Sides key={what} label={LABELS[what]} old={value("old", what)} now={value("now", what)} />
      ))}
    </li>
  );
}

/** One value, old and new side by side. */
function Sides({ label, old, now }: { label: string; old: ReactNode; now: ReactNode }) {
  return (
    <dl className="grid grid-cols-2 gap-3 text-xs">
      <div className="min-w-0">
        <dt className={HEAD}>{label}, old</dt>
        <dd className="break-words tabular-nums text-foreground">{old}</dd>
      </div>
      <div className="min-w-0">
        <dt className={HEAD}>{label}, today</dt>
        <dd className="break-words font-medium tabular-nums text-foreground">{now}</dd>
      </div>
    </dl>
  );
}
