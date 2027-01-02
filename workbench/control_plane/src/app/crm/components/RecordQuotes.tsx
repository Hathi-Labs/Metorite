"use client";

/**
 * The quotes of a deal, as a list on its Overview (CRX 10g-2, task 7295, crm_complete.md §16 10g).
 *
 * Interaction: a member opens a deal, presses "Make a quote" and lands in the new quote
 * (`QuoteEditor`). Back in the list, each quote shows its version, its date, its state and its
 * subtotal. A press on a row opens it. A downloaded quote says so, and has no Delete (10g-3).
 * A quote with a next version says "Replaced", and has none too (10g-5).
 *
 * It shows only while `GET /crm/mode` says `quotes`. Each sum is a text of the gateway, and this
 * file adds nothing. `RecordQuotes` writes. `RecordQuotesView` draws from props.
 *
 * ⚠️ A delete asks first (`DESIGN_SYSTEM.md` §12, beat 4), because no route brings a quote back: a
 * new quote gets the prices of today and another version.
 */

import { useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toast";
import { accountHasLeft } from "@/lib/accountLeave";
import { failureWords } from "@/lib/failureWords";

import { CrmError } from "../lib/api";
import {
  DELETE_LEFT,
  DELETE_UNSURE,
  deleteQuote,
  DOWNLOADED,
  goneText,
  OPEN_FIELD_FIRST,
  QUOTES_EMPTY,
  QUOTES_FAILED,
  REPLACED,
  rowLine,
  STATE_TONES,
  stateWords,
  quoteName,
  sumText,
  WITH_TAX,
  type QuoteRow,
} from "../lib/quotes";
import { useTemplates, type Template } from "../lib/quoteTemplates";
import { moveFocus, openGate, type Gate } from "../lib/quotePlace";
import type { QuoteFormState } from "../lib/quoteStore";
import type { DealQuotes } from "../lib/useDealQuotes";
import { PickTemplate } from "./QuoteTemplates";

export default function RecordQuotes({ quotes, currency }: {
  quotes: DealQuotes;
  /** The currency of the deal. A quote keeps it for good. */
  currency: string;
}) {
  const toast = useToast();
  const { store, state, rows, failed, refresh } = quotes;
  const templates = useTemplates();
  const [asked, setAsked] = useState<QuoteRow | null>(null);
  const [busy, setBusy] = useState(false);

  const remove = async () => {
    if (!asked || busy) return;
    const key = `crm-quote-delete:${asked.id}`;
    const { version } = asked;
    if (accountHasLeft()) {
      setAsked(null);
      toast.show({ key, variant: "error", title: DELETE_LEFT });
      return;
    }
    setBusy(true);
    try {
      await deleteQuote(asked.id);
      store.forget(asked.id);
      toast.show({ key, variant: "success", title: `Quote deleted: version ${version}` });
    } catch (error) {
      const status = error instanceof CrmError ? error.status : 0;
      // Gone already is what the member asked for.
      if (status === 404) store.forget(asked.id);
      if (status === 404) toast.show({ key, variant: "success", title: goneText(version) });
      else if (status >= 400 && status < 500) toast.show({ key, variant: "error", title: failureWords(error) });
      else toast.show({ key, variant: "error", title: DELETE_UNSURE });
    } finally {
      setBusy(false);
      setAsked(null);
      refresh();
    }
  };

  return (
    <>
      <RecordQuotesView
        rows={rows}
        failed={failed}
        making={state.making}
        makingText={state.makingText}
        takeBack={store.takeBack}
        opening={state.opening}
        ready={state.ready}
        told={state.told}
        onMake={(gate) => void store.make(currency, gate)}
        templates={templates.data?.templates}
        onPick={(template, gate) =>
          // A refusal can say that the list is old.
          void store.make(currency, gate, { template_id: template.id }).then(() => store.get().making === "refused" && templates.refresh())
        }
        gone={state.gone?.names}
        onWithout={(gate) => void store.make(currency, gate, state.gone!.from)}
        onAgain={(gate) => void store.makeAgain(gate)}
        onOpen={(id, gate, version) => void store.open(id, gate, version)}
        onDelete={setAsked}
        onRetry={refresh}
      />
      <ConfirmDialog
        open={asked !== null}
        title="Delete this quote?"
        subject={asked ? `Version ${asked.version}` : null}
        body={asked ? `${deleteWords(asked.item_count)} This cannot be undone.` : ""}
        confirmLabel="Delete quote"
        icon="Trash2"
        busy={busy}
        onConfirm={() => void remove()}
        onCancel={() => {
          if (!busy) setAsked(null);
        }}
      />
    </>
  );
}

/** What goes with the quote. */
export function deleteWords(items: number): string {
  if (items === 0) return "It has no products.";
  return items === 1 ? "Its 1 product line goes with it." : `Its ${items} product lines go with it.`;
}

export function RecordQuotesView({
  rows,
  failed = false,
  making = "idle",
  makingText = "",
  opening = null,
  ready = null,
  told = "",
  takeBack,
  templates = [],
  onPick,
  gone,
  onWithout,
  onMake,
  onAgain,
  onOpen,
  onDelete,
  onRetry,
}: {
  rows: QuoteRow[] | null;
  failed?: boolean;
  making?: QuoteFormState["making"];
  makingText?: string;
  /** The quote that the member comes back from, once. Its row takes the focus. */
  takeBack?: () => string | null;
  opening?: QuoteFormState["opening"];
  ready?: QuoteFormState["ready"];
  told?: string;
  templates?: readonly Template[];
  onPick?: (template: Template, gate: Gate) => void;
  /** The names of the products of the template that are gone. The member can go on without them. */
  gone?: readonly string[];
  onWithout?: (gate: Gate) => void;
  onMake: (gate: Gate) => void;
  onAgain: (gate: Gate) => void;
  onOpen: (id: string, gate: Gate, version: number | null) => void;
  onDelete: (row: QuoteRow) => void;
  onRetry: () => void;
}) {
  const box = useRef<HTMLElement>(null);
  // Only on the way back from the editor, so an open of the deal leaves the focus alone.
  useEffect(() => {
    const back = takeBack?.();
    if (!back) return;
    const find = (what: string) => box.current?.querySelector<HTMLElement>(what);
    moveFocus(find(`[data-quote-row="${back}"]`) ?? find("[data-quotes-make]"));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as the list comes back
  }, []);
  return (
    <section ref={box} className="border-t border-border px-4 py-3" aria-label="Quotes" data-record-quotes="">
      <div className="mb-2 flex min-h-6 flex-wrap items-center justify-between gap-x-2">
        <h3 className="text-[10px] uppercase tracking-wide text-muted-foreground">Quotes</h3>
        {/* After a lost answer, only "Try again" stays. A new press could make a second quote. */}
        {making !== "unsure" ? (
          <div className="flex flex-wrap items-center">
            {onPick && templates.length > 0 ? (
              <PickTemplate templates={templates} disabled={making === "running"} onPick={(t, opener) => onPick(t, openGate(box.current, opener))} />
            ) : null}
            <Button variant="ghost" size="sm" icon="Plus" data-quotes-make="" loading={making === "running"} onClick={() => onMake(openGate(box.current))}>
              Make a quote
            </Button>
          </div>
        ) : null}
      </div>
      {makingText ? (
        <div role="alert" className="mb-2 flex flex-wrap items-center gap-2 text-xs text-destructive">
          <span className="min-w-0 break-words">{makingText}</span>
          {gone?.length ? (
            <ul className="w-full list-disc pl-4" data-quotes-gone="">
              {gone.map((name, n) => (
                <li key={n} className="break-words">
                  <bdi>{name}</bdi>
                </li>
              ))}
            </ul>
          ) : null}
          {making === "unsure" ? (
            <Button variant="secondary" size="sm" onClick={() => onAgain(openGate(box.current))}>
              Try again
            </Button>
          ) : gone?.length && onWithout ? (
            <Button variant="secondary" size="sm" onClick={() => onWithout(openGate(box.current))}>
              Make it without them
            </Button>
          ) : null}
        </div>
      ) : null}
      {/* It is always there, so a screen reader hears the words that come into it. */}
      <div className={`flex flex-wrap items-center gap-2 text-xs ${ready || told ? "mb-2" : ""}`}>
        <p role="status" className={`min-w-0 break-words ${ready?.failed ? "text-destructive" : "text-foreground"}`}>
          {[told, ready ? ready.failed ?? `Quote ${ready.version} is ready.${ready.form ? ` ${OPEN_FIELD_FIRST}` : ""}` : ""].filter(Boolean).join(" ") || null}
        </p>
        {ready ? (
          <Button variant="secondary" size="sm" aria-busy={opening === ready.id || undefined} onClick={() => onOpen(ready.id, openGate(box.current), ready.version)}>
            {opening === ready.id ? "Opening…" : ready.failed ? "Try again" : "Open it"}
          </Button>
        ) : null}
      </div>
      {failed ? (
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span>{QUOTES_FAILED}</span>
          <Button variant="ghost" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : rows === null ? (
        <p className="text-xs text-muted-foreground">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">{QUOTES_EMPTY}</p>
      ) : (
        <ul className="space-y-1">
          {rows.map((row) => (
            <li key={row.id} className="flex min-w-0 items-center gap-1">
              <Button
                variant="ghost"
                size="none"
                layout="flex flex-col items-stretch"
                className="-ml-1 min-w-0 flex-1 gap-0.5 px-1 py-1 text-left"
                data-quote-row={row.id}
                aria-busy={opening === row.id || undefined}
                onClick={() => onOpen(row.id, openGate(box.current), row.version)}
              >
                <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
                  <span className="text-xs text-foreground">{quoteName(row)}</span>
                  <Badge tone={row.issued_at || row.replaced_by ? "neutral" : STATE_TONES[row.state]} size="xs">
                    {row.replaced_by ? REPLACED : row.issued_at ? DOWNLOADED : stateWords(row)}
                  </Badge>
                  {ready?.made && ready.id === row.id ? (
                    <Badge tone="primary" size="xs">
                      New
                    </Badge>
                  ) : null}
                  {row.subtotal !== null ? (
                    <span className="ml-auto text-xs tabular-nums text-foreground">
                      {sumText(row.tax?.total ?? row.subtotal, row.currency)}
                      {row.tax?.total ? <span className="text-muted-foreground"> {WITH_TAX}</span> : null}
                    </span>
                  ) : null}
                </span>
                <span className="block text-[11px] text-muted-foreground">{opening === row.id ? "Opening…" : rowLine(row)}</span>
              </Button>
              {/* A downloaded or a replaced quote stays, so its number never names another one. */}
              {row.issued_at || row.replaced_by ? (
                // The place of Delete, so the sums of all rows stand in one line.
                <Button variant="ghost" size="icon-xs" icon="Trash2" className="invisible" data-quote-no-delete="" aria-hidden tabIndex={-1} disabled />
              ) : (
                <Button
                  variant="ghost"
                  size="icon-xs"
                  icon="Trash2"
                  aria-label={`Delete version ${row.version}`}
                  title="Delete this quote"
                  onClick={() => onDelete(row)}
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
