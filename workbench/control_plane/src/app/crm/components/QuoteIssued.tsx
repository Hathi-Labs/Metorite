"use client";

/**
 * A version that does not change, as text, and the Download of each quote (CRX 10g-3 and 10g-5,
 * tasks 7296 and 7298, crm_complete.md §16 10g).
 *
 * Interaction: a member opens a priced, saved quote, presses "Download" and gets an A4 PDF marked
 * DRAFT. The quote then shows as text, with the day of the download. The next version takes a change
 * (`QuoteNext.tsx`), and the older version then names it and opens it.
 *
 * ⚠️ Nothing here is a field. The gateway refuses each change of such a quote (409
 * `quote_issued` or `quote_replaced`). Each sum is a text of the gateway.
 *
 * Fence: `recordQuotes.live.test.tsx`.
 */

import type { ReactNode } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";

import {
  BEFORE_DOWNLOAD,
  COMPANY_TERMS,
  dayText,
  DETAILS_LINK,
  discountText,
  gstText,
  DOWNLOADED,
  issuedText,
  LOAD_NEW,
  momentDay,
  NO_PRICE,
  OLD_PRICE,
  OPTIONAL_HELP,
  OPTIONAL_TITLE,
  printed,
  REPLACED,
  quoteTitle,
  replacedText,
  SAVE_AGAIN,
  SAVE_FIRST,
  STATE_OPTIONS,
  sumText,
  TERM_KEYS,
  TERM_LABELS,
  TERMS_TITLE,
  type Party,
  type Quote,
  type QuoteLine,
  type Terms,
} from "../lib/quotes";
import type { QuoteFormState, QuoteStore } from "../lib/quoteStore";
import QuoteNext from "./QuoteNext";
import QuoteTotals from "./QuoteTotals";

const HEAD = "text-[10px] uppercase tracking-wide text-muted-foreground";

export function DownloadButton({ store, state }: { store: QuoteStore; state: QuoteFormState }) {
  const { mend } = state.download;
  const running = state.download.running && mend !== "load";
  // It stays on while the file is made, so it keeps the focus. The store takes one press.
  return (
    <Button variant="secondary" icon="Download" disabled={state.saving} aria-busy={running || undefined} onClick={() => void store.download()}>
      {running ? "Making the PDF…" : "Download"}
    </Button>
  );
}

/** What a download does, or why there is no file. */
export function DownloadWords({ store, state, dirty, again }: { store: QuoteStore; state: QuoteFormState; dirty: boolean; again?: () => void }) {
  const { running, words, mend } = state.download;
  const why = words === SAVE_FIRST && !dirty ? "" : words;
  return (
    <div className="mt-1 text-xs">
      {state.saved?.issued_at === null ? <p className="text-muted-foreground">{BEFORE_DOWNLOAD}</p> : null}
      <p role="alert" className={why ? "break-words text-destructive" : "sr-only"}>
        {why}
        {why && mend === "details" ? (
          <>
            {" "}
            {/* A new tab, so the quote stays here. crm-link-external: it opens beside this page. */}
            <a href={DETAILS_LINK} target="_blank" rel="noopener" className="cc-link rounded text-primary underline underline-offset-2">
              Open Company details
            </a>
          </>
        ) : null}
      </p>
      {/* A form with unsaved changes stays. Its save then asks which version to keep. */}
      {why && mend === "load" && !dirty ? (
        <Button variant="secondary" size="sm" className="mt-1" aria-busy={running || undefined} onClick={() => void store.loadNew()}>
          {running ? "Loading…" : LOAD_NEW}
        </Button>
      ) : null}
      {/* Save is off on a form with no change, so the mend has its own button. The mark beside Save says a failure. */}
      {why && mend === "save" && !dirty && again ? (
        <Button variant="secondary" size="sm" className="mt-1" disabled={state.saving} onClick={again}>
          {SAVE_AGAIN}
        </Button>
      ) : null}
    </div>
  );
}

export default function QuoteIssued({ store, state, quote, back }: {
  store: QuoteStore;
  state: QuoteFormState;
  quote: Quote;
  back: ReactNode;
}) {
  const newer = quote.replaced_by;
  const { counted, optional } = printed(quote.lines);
  const list = (lines: QuoteLine[]) => (
    <ol className="divide-y divide-border">
      {lines.map((line) => (
        <li key={line.id} className="py-2 first:pt-0">
          <Row line={line} currency={quote.currency} />
        </li>
      ))}
    </ol>
  );
  return (
    <>
      <div data-quote-issued="" className="@container min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-3 short:flex-none short:overflow-visible">
        <div className="space-y-2">
          <div className="-ml-2">{back}</div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 tabIndex={-1} data-quote-title="" className="cc-link rounded text-sm font-semibold text-foreground outline-none">
              {quoteTitle(quote)}
            </h3>
            <Badge tone="neutral" size="sm">
              {newer ? REPLACED : DOWNLOADED}
            </Badge>
            <span className="ml-auto text-xs text-muted-foreground">Prices in {quote.currency}</span>
          </div>
          <p role="status" className="break-words text-xs text-foreground">
            {[quote.issued_at ? (newer ? `Downloaded on ${momentDay(quote.issued_at)}.` : issuedText(quote.issued_at)) : "", newer ? replacedText(newer.version) : ""].filter(Boolean).join(" ")}
          </p>
          <QuoteNext store={store} quote={quote} dirty={false} off={state.download.running} />
        </div>
        <dl className="grid grid-cols-2 gap-3 text-xs">
          <Fact name="Date of the quote">{dayText(quote.quote_date)}</Fact>
          <Fact name="Valid until">{dayText(quote.valid_until) || "No last day"}</Fact>
        </dl>
        <section aria-labelledby="quote-lines" className="space-y-2">
          <h4 id="quote-lines" className={HEAD}>
            Products
          </h4>
          {list(counted)}
        </section>
        <QuoteTotals quote={quote} />
        {optional.length > 0 ? (
          <section aria-labelledby="quote-optional" className="space-y-2 border-t border-border pt-3">
            <h4 id="quote-optional" className={HEAD}>
              {OPTIONAL_TITLE}
            </h4>
            <p className="text-[11px] text-muted-foreground">{OPTIONAL_HELP}</p>
            {list(optional)}
          </section>
        ) : null}
        <Address title="Invoice address" party={quote.bill_to} />
        <Address title="Delivery address" party={quote.ship_to} />
        {quote.terms ? (
          <section aria-labelledby="quote-terms" className="space-y-2 border-t border-border pt-3">
            <h4 id="quote-terms" className={HEAD}>
              {TERMS_TITLE}
            </h4>
            <TermWords terms={quote.terms} />
          </section>
        ) : null}
      </div>
      {/* Nobody has this file, and the gateway gives no first file of a replaced version. */}
      {quote.issued_at ? (
        <div className="pb-askbar shrink-0 short:pb-3! border-t border-border bg-background px-4 py-3 glass:bg-card">
          <DownloadButton store={store} state={state} />
          <DownloadWords store={store} state={state} dirty={false} />
        </div>
      ) : null}
    </>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-muted-foreground">{name}</dt>
      <dd className="break-words text-foreground">{children}</dd>
    </div>
  );
}

/** The own words as text. An empty one says whose words print. */
export function TermWords({ terms }: { terms: Terms }) {
  return (
    <dl className="space-y-2 text-xs">
      {TERM_KEYS.map((name) => (
        <div key={name} className="min-w-0">
          <dt className="text-[11px] text-muted-foreground">{TERM_LABELS[name]}</dt>
          <dd className={`whitespace-pre-line break-words ${terms[name] ? "text-foreground" : "text-muted-foreground"}`}>{terms[name] || COMPANY_TERMS}</dd>
        </div>
      ))}
    </dl>
  );
}

function Row({ line, currency }: { line: QuoteLine; currency: string }) {
  if (line.kind !== "item") {
    return <p className={`whitespace-pre-line break-words text-xs ${line.kind === "section" ? "font-semibold text-foreground" : "text-muted-foreground"}`}>{line.text}</p>;
  }
  const off = discountText(line.discount_bp);
  const gst = gstText(line.gst_bp);
  return (
    <div className="flex items-start justify-between gap-3 text-xs">
      <div className="min-w-0">
        <p className="break-words font-medium text-foreground">
          <bdi>{line.name || line.sku}</bdi>
        </p>
        {/* `bdi`: a mark in a unit cannot turn the numbers after it. */}
        <p className="break-words text-[11px] tabular-nums text-muted-foreground">
          {line.qty} <bdi>{line.unit}</bdi> · {line.price === null ? NO_PRICE : `${sumText(line.price, currency)} for one`}
          {line.old_price ? <span className="font-medium text-warning"> · {OLD_PRICE}</span> : null}
          {off ? ` · ${off}% discount` : null}
          {line.hsn_sac ? (
            <>
              {" "}
              · HSN <bdi>{line.hsn_sac}</bdi>
            </>
          ) : null}
          {gst ? ` · GST ${gst}` : null}
        </p>
      </div>
      <p className="shrink-0 text-right tabular-nums text-foreground">{sumText(line.amount, currency)}</p>
    </div>
  );
}

function Address({ title, party }: { title: string; party: Party }) {
  const state = party.state_code ? STATE_OPTIONS.find((o) => o.value === party.state_code)?.label ?? party.state_code : "";
  const lines = [party.name, party.address, [state, party.pin].filter(Boolean).join(" "), party.gstin ? `GSTIN ${party.gstin}` : ""].filter(Boolean);
  return (
    <section className="space-y-1 border-t border-border pt-3">
      <h4 className={HEAD}>{title}</h4>
      <p className="whitespace-pre-line break-words text-xs text-foreground">{lines.join("\n") || "Not given"}</p>
    </section>
  );
}
