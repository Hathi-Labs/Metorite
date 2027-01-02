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
 * "Download" makes the PDF of the saved quote (10g-3). The quote then shows as text
 * (`QuoteIssued.tsx`), because a downloaded version does not change.
 *
 * ⚠️ It never works out a sum. While the form is not saved, each old sum reads "Was ₹…" and the
 * totals say that a save updates them.
 *
 * Fence: `recordQuotes.live.test.tsx`.
 */

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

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
  OPTIONAL_HELP,
  OPTIONAL_TITLE,
  optionalSections,
  parts,
  SECTION_GOES,
  NEEDS_PRICE,
  OLD_PRICE,
  PARTY_KEYS,
  PARTY_LABELS,
  productHit,
  PRODUCTS_LINK,
  STATE_OPTIONS,
  STATE_TONES,
  quoteTitle,
  stateWords,
  sumText,
  TODAY_COMES,
  type ItemLine,
  type PartyKey,
  type Quote,
  gstText,
} from "../lib/quotes";
import { backTo, fieldNow, focusPart, goTo, inView, keepField, moveFocus, moveView, partOf, placeNow, type Field as FieldAt, type Place } from "../lib/quotePlace";
import type { LineDraft, QuoteDraft, QuoteFormState, QuoteStore } from "../lib/quoteStore";
import type { DealQuotes } from "../lib/useDealQuotes";
import QuoteNext from "./QuoteNext";
import QuoteIssued, { DownloadButton, DownloadWords } from "./QuoteIssued";
import QuoteTotals from "./QuoteTotals";

/** How long the Undo of a dropped line or form stays on the screen. */
const UNDO_MS = 10_000;
const MOVED_ON = "Nothing was put back, because the quote changed after that.";
/** The border of a refused field, as on the Company details form. */
const REFUSED = "aria-invalid:border-destructive glass:aria-invalid:border-destructive";
const HEAD = "text-[10px] uppercase tracking-wide text-muted-foreground";
const LABEL = "text-[11px] text-muted-foreground";

/** Longer than the wait of `askBarClearance.ts`. */
const ROOM_MS = 350;
/** The way to a refused place, for a member who typed on. */
const SHOW = "Show the problem";
const PROBLEM = "crm-quote:problem";
/** A small act in a line of words. 24 px is the least target size, and a rem gives 21 at compact density. */
const ACT = "min-h-[24px] text-[11px] underline";

/** A control of one line, for the focus after a move, an add or a remove. */
const spot = (key: string, part: "text" | "up" | "down" | "remove" | "optional") => `[data-spot="${key}-${part}"]`;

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
  // What the member typed stays on the screen, also when somebody else downloaded the quote or made its next version.
  const issued = state.saved !== null && Boolean(state.saved.issued_at || state.saved.replaced_by) && !dirty;
  // The button that opened the quote, or downloaded it, is gone. So the title takes the focus.
  useEffect(() => {
    moveFocus(box.current?.querySelector<HTMLElement>("[data-quote-title]"));
  }, [loaded, issued, state.loads]);

  const back = (
    <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={() => mayLeave(dirty) && store.close()}>
      All quotes
    </Button>
  );
  return (
    <div ref={box} data-quote-editor="" className="flex min-h-0 flex-1 flex-col short:flex-none">
      {state.saved && issued ? (
        <QuoteIssued store={store} state={state} quote={state.saved} back={back} />
      ) : state.saved && state.draft ? (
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
  /** The control that takes the focus after the next draw, and the one that the member pressed for it. */
  const focusNext = useRef<{ to: string; from: Element | null } | null>(null);
  const nextFocus = (to: string) => {
    focusNext.current = { to, from: document.activeElement };
  };
  useEffect(() => {
    const next = focusNext.current;
    focusNext.current = null;
    if (next) moveFocus(box.current?.querySelector<HTMLElement>(next.to), { from: next.from });
  }, [draft.lines]);
  const conflictBox = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const { conflict, errors, refusal, refusalText, invalidCount } = state;
  const mark = () => bar.current?.querySelector<HTMLElement>("[data-save-mark]");
  const title = () => box.current?.querySelector<HTMLElement>("[data-quote-title]");
  /** The place that the last refusal is about. */
  const problem = () =>
    conflictBox.current ?? box.current?.querySelector<HTMLElement>('[aria-invalid="true"], [data-quote-refused]') ?? mark();
  const showProblem = () => {
    toast.dismiss(PROBLEM);
    goTo(problem());
  };

  // ── The place of the member, over an answer (`lib/quotePlace.ts`) ──────────
  /** The field of the last focus in the form. */
  const last = useRef<Element | null>(null);
  const field = useRef<FieldAt | null>(null);
  /** The place before the box of a 409 came. The box can give the form another scroller. */
  const place = useRef<Place | null>(null);
  /** The answer of the member to that box. */
  const chose = useRef<{ act: "keep" | "theirs"; place: Place | null } | null>(null);
  // The store calls before React draws, so the old layout still stands here.
  useEffect(
    () =>
      store.subscribe(() => {
        if (!box.current) return;
        field.current = fieldNow(box.current);
        if (store.get().conflict && !conflictBox.current) place.current = placeNow(box.current, last.current);
      }),
    [store],
  );
  useLayoutEffect(() => {
    const [own, end] = [field.current, chose.current];
    field.current = null;
    if (own) keepField(own);
    if (conflict || !end || !box.current) return;
    chose.current = null;
    const part = backTo(box.current, end.place);
    // Save is off while it runs, so the mark beside it takes the focus, as after a press of Save.
    if (end.act === "keep") moveFocus(mark(), { stay: part !== null });
    else if (part) focusPart(part);
    else moveFocus(title());
  }, [state, conflict]);
  const choose = (act: "keep" | "theirs") => {
    const form = box.current;
    if (!form) return;
    const now = placeNow(form, last.current);
    chose.current = { act, place: now?.top == null ? place.current ?? now : now };
  };

  // The answer of a save. It moves the focus or the view by the rule of `lib/quotePlace.ts`. When
  // it moves nothing and the save bar is not on the screen, a toast says the reason and goes there.
  const shown = useRef({ conflict, refusal, refusalText, invalidCount });
  /** The Undo that the member pressed. The box of a 409 can come back by it. */
  const pressed = useRef<Element | null>(null);
  useEffect(() => {
    const was = shown.current;
    shown.current = { conflict, refusal, refusalText, invalidCount };
    const from = pressed.current;
    pressed.current = null;
    // Another tab of the deal, and back: the words are old, so nothing moves.
    if (was.conflict === conflict && was.refusalText === refusalText && was.invalidCount === invalidCount) return;
    if (!conflict && !refusalText) return;
    const moved = conflict || refusal === "invalid" ? moveFocus(problem(), { from, late: true }) : moveView(bar.current);
    const later = conflict
      ? // The room above the Ask bar comes a moment after a new scroller (`askBarClearance.ts`).
        setTimeout(() => {
          const own = box.current && fieldNow(box.current);
          if (!moveView(conflictBox.current) && own) keepField(own);
        }, ROOM_MS)
      : undefined;
    const tell = !moved && bar.current !== null && !inView(bar.current);
    if (tell) toast.show({ key: PROBLEM, variant: "error", title: refusalText, action: { label: SHOW, onClick: showProblem } });
    return () => {
      clearTimeout(later);
      if (tell) toast.dismiss(PROBLEM);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one run for each answer
  }, [conflict, refusal, refusalText, invalidCount]);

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
      pressed.current = document.activeElement?.closest("button") ?? null;
      if (back()) toast.dismiss(key);
      else toast.show({ key, variant: "error", title: MOVED_ON });
    };
    const entry = { label, undo, redo: () => {} };
    record(entry);
    toast.show({ key, title, timeout: UNDO_MS, action: { label: "Undo", onClick: () => void undoEntry(entry).catch(() => {}) } });
  };

  const save = () => void action.run({ write: store.save });
  const again = () => {
    save();
    // A button that turns off drops the focus to the page. The live region of the mark says the result.
    moveFocus(mark());
  };
  const stored = new Map(saved.lines.map((l) => [l.id, l]));
  const full = draft.lines.length >= MAX_LINES;
  const { counted, optional } = parts(draft.lines);
  const goes = optionalSections(draft.lines);
  /** The gateway knows the mark of an optional product. */
  const marks = saved.optional_count !== undefined;
  /** The part of the form that holds *line*. A move stays in it. */
  const partWith = (line: LineDraft) => (line.optional ? optional : counted);
  /** The products of the last search, because a pick gives an id and a name only. */
  const found = useRef(new Map<string, CatalogProduct>());

  const addText = (kind: "section" | "note") => {
    const key = store.addText(kind);
    if (!key) return;
    nextFocus(spot(key, "text"));
    setSaid(`Added a ${kind} as line ${counted.length + 1}.`);
  };
  const move = (line: LineDraft, at: number, step: 1 | -1) => {
    const to = at + step;
    // The button at the end of the list turns off, so the other one takes the focus.
    const own = partWith(line);
    const last = to === 0 || to === own.length - 1;
    const down = last ? step === -1 : step === 1;
    nextFocus(spot(line.key, down ? "down" : "up"));
    store.move(line.key, step);
    setSaid(`Moved to line ${to + 1} of ${own.length}.`);
  };
  const setOptional = (line: LineDraft, on: boolean) => {
    // The line goes to the other part of the form, so its own button keeps the focus there.
    nextFocus(spot(line.key, "optional"));
    store.setLine(line.key, { optional: on });
    setSaid(on ? `${lineName(line)} is optional now. It stands after the totals.` : `${lineName(line)} is in the quote now.`);
  };
  const remove = (line: LineDraft, at: number) => {
    const name = lineName(line);
    const own = partWith(line);
    const next = own[at + 1] ?? own[at - 1];
    nextFocus(next ? spot(next.key, "remove") : "[data-quote-title]");
    offerUndo(line.key, `Removed ${name}`, `removed ${name}`, store.remove(line.key));
  };

  return (
    <>
      <div
        ref={box}
        data-quote-form=""
        onFocusCapture={(e) => {
          last.current = partOf(e.currentTarget, e.target);
          // The member works on under the box, so that place is the newer one.
          place.current = null;
        }}
        className="@container min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-3 short:flex-none short:overflow-visible"
      >
        <p className="sr-only" role="status">
          {said}
        </p>
        <div className="space-y-2">
          <div className="-ml-2">{back}</div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 tabIndex={-1} data-quote-title="" className="cc-link rounded text-sm font-semibold text-foreground outline-none">
              {quoteTitle(saved)}
            </h3>
            {/* The state is of the saved quote, so it hides with the old sums. */}
            {dirty ? null : (
              <Badge tone={STATE_TONES[saved.state]} size="sm">
                {stateWords(saved)}
              </Badge>
            )}
            <span className="ml-auto text-xs text-muted-foreground">Prices in {saved.currency}</span>
          </div>
          <QuoteNext store={store} quote={saved} dirty={dirty} off={state.saving || state.download.running} />
        </div>

        {/* A download prints the saved quote, so nobody types while it runs. */}
        <fieldset disabled={state.download.running} className="min-w-0 space-y-5">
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
            {optional.length > 0 && !counted.some((l) => l.kind === "item") ? (
              <p className="text-xs text-muted-foreground">Each product is optional. Add one to the quote for a total.</p>
            ) : null}
            {draft.lines.length === 0 ? (
              <p className="text-xs text-muted-foreground">No products yet. Search one below to add it.</p>
            ) : (
              <ol className="space-y-2">
                {counted.map((line, n) => (
                  <Line
                    key={line.key}
                    line={line}
                    at={n}
                    count={counted.length}
                    stored={line.id === null ? undefined : stored.get(line.id)}
                    currency={saved.currency}
                    dirty={dirty}
                    errors={errors}
                    store={store}
                    onMove={(step) => move(line, n, step)}
                    onRemove={() => remove(line, n)}
                    goes={goes.has(line)}
                    onOptional={marks ? (on) => setOptional(line, on) : undefined}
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
                    if (product && store.addItem(product)) setSaid(`Added ${hit.name} as line ${counted.length + 1}.`);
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

          <QuoteTotals quote={saved} dirty={dirty} tick={{ off: draft.tax_off, set: store.setTaxOff, again, saving: state.saving }} />

          {optional.length > 0 ? (
            <section aria-labelledby="quote-optional" data-quote-optional="" className="space-y-2 border-t border-border pt-3">
              <h4 id="quote-optional" className={HEAD}>
                {OPTIONAL_TITLE}
              </h4>
              <p className="text-[11px] text-muted-foreground">{OPTIONAL_HELP}</p>
              <ol className="space-y-2">
                {optional.map((line, n) => (
                  <Line
                    key={line.key}
                    line={line}
                    at={n}
                    count={optional.length}
                    stored={line.id === null ? undefined : stored.get(line.id)}
                    currency={saved.currency}
                    dirty={dirty}
                    errors={errors}
                    store={store}
                    onMove={(step) => move(line, n, step)}
                    onRemove={() => remove(line, n)}
                    goes={false}
                    onOptional={marks ? (on) => setOptional(line, on) : undefined}
                  />
                ))}
              </ol>
            </section>
          ) : null}

          <PartyFields side="bill_to" title="Invoice address" draft={draft} errors={errors} store={store} />
          <PartyFields side="ship_to" title="Delivery address" draft={draft} errors={errors} store={store} />
        </fieldset>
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
                  choose("keep");
                  void action.run({ write: store.keepMine });
                }}
              >
                Keep what I typed and save
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  choose("theirs");
                  offerUndo("theirs", "The quote shows the saved version now", "used the saved version", store.takeTheirs());
                }}
              >
                Use the saved version
              </Button>
            </div>
          </div>
        ) : (
          <div data-quote-home="" className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Button
              disabled={!dirty || state.saving || state.download.running}
              onClick={again}
            >
              Save quote
            </Button>
            <DownloadButton store={store} state={state} />
            <SaveMark action={markOf(state, action, save)} className="w-auto min-w-0" />
            {refusal === "invalid" ? (
              <Button variant="text" size="none" className={ACT} onClick={showProblem}>
                {SHOW}
              </Button>
            ) : null}
            {dirty ? (
              <span className="ml-auto">
                <UnsavedMark label />
              </span>
            ) : null}
          </div>
        )}
        {conflict ? null : <DownloadWords store={store} state={state} dirty={dirty} again={again} />}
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

function Line({ line, at, count, stored, currency, dirty, errors, store, onMove, onRemove, goes, onOptional }: {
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
  /** A section that the PDF shows with the optional products. */
  goes: boolean;
  /** Absent while the gateway does not know an optional product. */
  onOptional?: (on: boolean) => void;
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
      <li data-line={line.key} data-line-id={line.id ?? undefined} className={`rounded-lg border p-3 ${line.kind === "section" ? "border-border bg-secondary/50" : "border-border"}`}>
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
        {goes && line.kind === "section" ? <p className="mt-1 break-words text-[11px] text-muted-foreground">{SECTION_GOES}</p> : null}
        {refused}
      </li>
    );
  }

  const item = stored?.kind === "item" ? stored : null;
  const gst = gstText(item?.gst_bp);
  return (
    <li data-line={line.key} data-line-id={line.id ?? undefined} className="space-y-2 rounded-lg border border-border p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 pt-0.5">
          <p className="break-words text-xs font-medium text-foreground">{line.name || line.sku}</p>
          <p className="break-words text-[11px] text-muted-foreground">
            {[line.sku, item?.hsn_sac ? `HSN ${item.hsn_sac}` : "", gst ? `GST ${gst}` : ""].filter(Boolean).join(" · ")}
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
      {onOptional ? (
        <Button
          variant="text"
          size="none"
          className={ACT}
          data-spot={`${line.key}-optional`}
          aria-label={line.optional ? `Add ${name} to the quote` : `Make ${name} optional`}
          onClick={() => onOptional(!line.optional)}
        >
          {line.optional ? "Add to the quote" : "Make optional"}
        </Button>
      ) : null}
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
          {sumText(item.price, currency)} for one ·{" "}
          {item.old_price ? <span className="font-medium text-warning">{OLD_PRICE}</span> : `Price of ${dayText(item.price_day)}`}
        </p>
      )}
      {line.today ? (
        <span className="flex flex-wrap items-center gap-x-2">
          <span className="text-foreground">{TODAY_COMES}</span>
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
