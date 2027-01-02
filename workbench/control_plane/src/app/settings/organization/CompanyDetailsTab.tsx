"use client";

/**
 * Organisation → Company details: what a quote prints about the company
 * (OI-6a, task 7092).
 *
 * Owning spec: `project-docs/specs/organization_identity.md` §4a.
 *
 * It draws the store of `lib/documentDetails.ts`, whose seven rules apply here.
 * The page holds the store (`useDocumentDetails`), so a look at another tab
 * keeps what the admin typed, and why a save did not land. The gateway checks
 * each field, and each message draws beside its own field.
 *
 * Remove, Discard changes and Use their version drop text. Each one runs at once
 * and offers Undo, in a toast and with Ctrl+Z (`DESIGN_SYSTEM.md` §12, M5).
 *
 * Fence: `companyDetailsTab.live.test.tsx`.
 */

import { useCallback, useEffect, useRef, type ReactNode } from "react";

import Icon from "@/components/Icon";
import { useUndo } from "@/components/UndoProvider";
import UnsavedMark from "@/components/UnsavedMark";
import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import SaveMark, { type SaveMarkProps } from "@/components/ui/SaveMark";
import { SelectButton, type SelectOption } from "@/components/ui/SelectButton";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";
import type { UndoEntry } from "@/lib/undo";
import { IDLE_ACTION, useAction, type UseAction } from "@/lib/useAction";
import {
  CHARGE_GST,
  FIELDS,
  HIDE,
  LAYOUTS,
  LOAD_FAILED,
  NO_GST,
  SHOW,
  isDirty,
  sellersOf,
  type DetailsState,
  type DetailsStore,
  type FieldText,
  type Group,
  type PremisesDraft,
  type Step,
} from "./lib/documentDetails";
import { UsageLoadError } from "./UsageTab";

const CARD = "rounded-xl border border-border p-4 sm:p-5";
/** Room for the save bar, so a field that takes the focus is not under it. */
const CLEAR_OF_BAR = "scroll-mb-28 scroll-mt-4";
/**
 * The save bar stays in view, so Save is never a long scroll away. It takes the
 * fill of the pane under it. The solid shadow covers the room that the scroller
 * keeps for the Ask bar, so no field shows below the bar. That room is in px
 * (`--askbar-extra`), so a rem alone is too short in compact density. The shadow
 * has two steps, since one whole step starts below the end of a bar of one line.
 */
const BAR =
  "sticky -bottom-4 z-10 -mx-4 -mb-4 flex flex-col gap-3 border-t border-border px-4 py-3 sm:-mx-6 sm:px-6 " +
  "[--bar:var(--background)] glass:[--bar:var(--background-grouped,var(--background))] sm:glass:[--bar:var(--card)] " +
  "[--below:max(4rem,calc(var(--askbar-extra,0px)+0.5rem))] bg-[var(--bar)] " +
  "shadow-[0_calc(var(--below)/2)_0_0_var(--bar),0_var(--below)_0_0_var(--bar)]";
/** The border of a refused field. The variant wins over the border that `Input` and `SelectButton` set. */
export const REFUSED = "aria-invalid:border-destructive glass:aria-invalid:border-destructive";

/** How long an Undo stays on the screen. It gives back typed text, so it is longer than a plain toast. */
export const UNDO_MS = 10_000;
export const MOVED_ON = "Nothing was put back, because the form changed after that.";
export const NOT_AGAIN = "Nothing was dropped again, because the form changed after that.";
export const TYPED_ON = "Nothing was discarded, because you changed the form in the meantime.";

/** The offers of the tab that is on the screen now, by toast key. Null while no such tab is. */
let onScreen: Set<string> | null = null;

/**
 * One offer of Undo for each act that dropped text. The toast and Ctrl+Z run the
 * same entry of the one undo stack. An offer goes away with the tab, because
 * Undo never changes a form that the admin cannot see (`UndoProvider`, SCOPE). So an
 * act that ends while the tab is away makes no offer. When the admin is back on the
 * tab, it does (task 7249).
 */
function useOfferUndo(): (name: string, title: string, label: string, step: Step) => void {
  const { record, undoEntry, setScope } = useUndo();
  const toast = useToast();
  useEffect(() => {
    const keys = new Set<string>();
    onScreen = keys;
    setScope("organization:company-details");
    return () => {
      if (onScreen === keys) onScreen = null;
      setScope("organization");
      for (const key of keys) toast.dismiss(key);
    };
  }, [setScope, toast]);
  return useCallback(
    (name, title, label, step) => {
      if (onScreen === null) return;
      const key = `company-details:${name}`;
      onScreen.add(key);
      const run = (go: () => boolean, late: string) => () => {
        if (go()) toast.dismiss(key);
        else toast.show({ key, variant: "error", title: late });
      };
      const entry: UndoEntry = { label, undo: run(step.undo, MOVED_ON), redo: run(step.redo, NOT_AGAIN) };
      record(entry);
      toast.show({
        key,
        title,
        timeout: UNDO_MS,
        action: { label: "Undo", onClick: () => void undoEntry(entry).catch(() => {}) },
      });
    },
    [record, undoEntry, toast],
  );
}

/**
 * What the mark beside Save shows. A refusal comes from the store and not from
 * `useAction`, so it is still there after a look at another tab.
 */
function markOf(
  state: DetailsState,
  action: UseAction,
  save: () => void,
  discard: () => void,
): SaveMarkProps["action"] {
  if (state.refusal && !state.saving) {
    return {
      ...IDLE_ACTION,
      phase: "failed",
      error: state.refusalText,
      retry: state.reading ? null : state.refusal === "fault" ? save : state.refusal === "unread" ? discard : null,
    };
  }
  // The save started before a look at another tab, so this `useAction` does not know it.
  if (state.saving && action.phase !== "running") return { ...IDLE_ACTION, phase: "running", pending: true };
  return action.phase === "failed" ? IDLE_ACTION : action;
}

function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** "INR - Indian Rupee", so nobody must know the code. */
function currencyName(code: string): string {
  try {
    return `${code} - ${new Intl.DisplayNames(["en"], { type: "currency" }).of(code) ?? code}`;
  } catch {
    return code;
  }
}

interface FieldProps {
  id: string;
  className: string;
  "aria-invalid"?: true;
  "aria-describedby"?: string;
}

/** The house drop-down, as tall as the text fields beside it. */
function Choice({
  field,
  label,
  value,
  options,
  onChange,
}: {
  field: FieldProps;
  label: string;
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
}) {
  return (
    <SelectButton
      id={field.id}
      describedBy={field["aria-describedby"]}
      invalid={field["aria-invalid"]}
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      filterAbove={10}
      containFocus
      nameHasValue
      widthClass="w-full"
      className={`h-9 text-sm glass:h-9 glass:px-3.5 glass:text-sm ${field.className}`}
    />
  );
}

/** The label, the control, then the message or the help. */
function Field({
  id,
  text,
  error,
  children,
}: {
  id: string;
  text: Pick<FieldText, "label" | "help" | "wide">;
  error?: string;
  children: (props: FieldProps) => ReactNode;
}) {
  const note = error ?? text.help;
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${text.wide ? "sm:col-span-2" : ""}`}>
      <label htmlFor={id} className="text-xs font-medium text-foreground">
        {text.label}
      </label>
      {children({
        id,
        className: `${CLEAR_OF_BAR} ${REFUSED}`,
        "aria-invalid": error ? true : undefined,
        "aria-describedby": note ? `${id}-note` : undefined,
      })}
      {note ? (
        <p id={`${id}-note`} className={`break-words text-xs ${error ? "text-destructive" : "text-muted-foreground"}`}>
          {note}
        </p>
      ) : null}
    </div>
  );
}

function GroupCard({
  title,
  help,
  group,
  state,
  store,
}: {
  title: string;
  help: string;
  group: Group;
  state: DetailsState;
  store: DetailsStore;
}) {
  return (
    <section aria-labelledby={`details-${group}`} className={CARD}>
      <h2 id={`details-${group}`} className="text-sm font-semibold text-foreground">
        {title}
      </h2>
      <p className="mt-1 text-xs text-muted-foreground">{help}</p>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        {FIELDS[group].map((f) => {
          const value = state.draft[group][f.name] ?? "";
          const set = (next: string) => store.setField(group, f.name, next);
          return (
            <Field key={f.name} id={`details-${group}-${f.name}`} text={f} error={state.errors[`${group}.${f.name}`]}>
              {(props) =>
                f.name === "currency" ? (
                  <Choice
                    field={props}
                    label={f.label}
                    value={value}
                    options={state.choices.currencies.map((code) => ({ value: code, label: currencyName(code) }))}
                    onChange={set}
                  />
                ) : f.lines ? (
                  <Textarea {...props} inputSize="lg" rows={3} value={value} onChange={(e) => set(e.target.value)} />
                ) : (
                  <Input
                    {...props}
                    inputSize="lg"
                    type={f.type ?? "text"}
                    inputMode={f.name === "validity_days" || f.name === "start" ? "numeric" : undefined}
                    autoComplete="off"
                    spellCheck={f.code ? false : undefined}
                    value={value}
                    onChange={(e) => set(e.target.value)}
                  />
                )
              }
            </Field>
          );
        })}
      </div>
    </section>
  );
}

/** One choice of on or off: the label and the help on the left, the switch on the right. */
function SwitchRow({
  id,
  text,
  error,
  checked,
  onChange,
}: {
  id: string;
  text: Pick<FieldText, "label" | "help">;
  error?: string;
  checked: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4 py-3 last:pb-0">
      <div className="min-w-0">
        <label htmlFor={id} className="text-xs font-medium text-foreground">
          {text.label}
        </label>
        <p id={`${id}-note`} className={`break-words text-xs ${error ? "text-destructive" : "text-muted-foreground"}`}>
          {error ?? text.help}
        </p>
      </div>
      <Switch
        id={id}
        classic="compact"
        describedBy={`${id}-note`}
        className={CLEAR_OF_BAR}
        checked={checked}
        onChange={onChange}
      />
    </div>
  );
}

/** GST on or off, and who sells (OI-6b-4, task 7493). */
function TaxCard({ state, store }: { state: DetailsState; store: DetailsStore }) {
  const [mode, seller] = FIELDS.tax;
  const on = state.draft.tax.mode === CHARGE_GST;
  const picked = state.draft.tax.seller_gstin;
  const sellers = sellersOf(state.draft);
  const options: SelectOption[] = [
    { value: "", label: sellers.length > 0 ? "Choose a GSTIN" : "Type a GSTIN under Company or Premises first" },
    ...sellers.map((s) => ({ value: s.gstin, label: `${s.gstin} - ${s.place}` })),
  ];
  // The admin changed or removed the address that sells. The gateway refuses it, so show it as it is.
  if (picked && !sellers.some((s) => s.gstin === picked)) {
    options.push({ value: picked, label: `${picked} - not in this form now` });
  }
  return (
    <section aria-labelledby="details-tax" className={CARD}>
      <h2 id="details-tax" className="text-sm font-semibold text-foreground">
        Tax
      </h2>
      <p className="mt-1 text-xs text-muted-foreground">
        Turn this on when your company is registered for GST and your prices are before tax.
      </p>
      <div className="mt-3 flex flex-col">
        <SwitchRow
          id="details-tax-mode"
          text={mode}
          error={state.errors["tax.mode"]}
          checked={on}
          onChange={(next) => {
            store.setField("tax", "mode", next ? CHARGE_GST : NO_GST);
            // With one GSTIN there is nothing to choose.
            if (next && !picked && sellers.length === 1) store.setField("tax", "seller_gstin", sellers[0].gstin);
          }}
        />
        {on ? (
          <div className="mt-3">
            <Field id="details-tax-seller_gstin" text={seller} error={state.errors["tax.seller_gstin"]}>
              {(props) => (
                <Choice
                  field={props}
                  label={seller.label}
                  value={picked}
                  options={options}
                  onChange={(next) => store.setField("tax", "seller_gstin", next)}
                />
              )}
            </Field>
          </div>
        ) : null}
      </div>
    </section>
  );
}

/** The look of a quote: one of three layouts (OI-6b-2, task 7494), and the columns (OI-6b-1, task 7492). */
function FormatCard({ state, store }: { state: DetailsState; store: DetailsStore }) {
  const [layout, ...columns] = FIELDS.format;
  return (
    <section aria-labelledby="details-format" className={CARD}>
      <h2 id="details-format" className="text-sm font-semibold text-foreground">
        Look of a quote
      </h2>
      <div className="mt-3">
        <Field id="details-format-layout" text={layout} error={state.errors["format.layout"]}>
          {(props) => (
            <Choice
              field={props}
              label={layout.label}
              value={state.draft.format.layout}
              options={LAYOUTS}
              onChange={(next) => store.setField("format", "layout", next)}
            />
          )}
        </Field>
      </div>
      <p className="mt-4 text-xs text-muted-foreground">
        Turn off a column that you do not use. The product, the quantity, the price and the amount always print.
        A new download of an old quote also follows this choice.
      </p>
      <div className="mt-3 flex flex-col divide-y divide-border">
        {columns.map((f) => (
          <SwitchRow
            key={f.name}
            id={`details-format-${f.name}`}
            text={f}
            error={state.errors[`format.${f.name}`]}
            checked={state.draft.format[f.name] !== HIDE}
            onChange={(on) => store.setField("format", f.name, on ? SHOW : HIDE)}
          />
        ))}
      </div>
    </section>
  );
}

function PremisesRow({
  row,
  number,
  state,
  store,
  nameRef,
  onRemove,
}: {
  row: PremisesDraft;
  number: number;
  state: DetailsState;
  store: DetailsStore;
  nameRef: (el: HTMLInputElement | null) => void;
  onRemove: () => void;
}) {
  const title = `Premises ${number}`;
  const id = (name: string) => `details-premises-${row.key}-${name}`;
  const error = (name: string) => state.errors[`premises.${row.key}.${name}`];
  return (
    <fieldset className="min-w-0 rounded-lg border border-border p-3 sm:p-4">
      <legend className="sr-only">{title}</legend>
      <div className="mb-3 flex items-center justify-between gap-2">
        <span aria-hidden className="text-xs font-semibold text-foreground">
          {title}
        </span>
        <Button type="button" size="sm" variant="ghost" icon="Trash2" aria-label={`Remove ${title}`} onClick={onRemove}>
          Remove
        </Button>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id={id("name")} text={{ label: "Name", help: "Such as: Pune factory.", wide: true }} error={error("name")}>
          {(props) => (
            <Input
              {...props}
              ref={nameRef}
              inputSize="lg"
              autoComplete="off"
              value={row.name}
              onChange={(e) => store.setPremises(row.key, "name", e.target.value)}
            />
          )}
        </Field>
        <Field id={id("address")} text={{ label: "Address", wide: true }} error={error("address")}>
          {(props) => (
            <Textarea
              {...props}
              inputSize="lg"
              rows={3}
              value={row.address}
              onChange={(e) => store.setPremises(row.key, "address", e.target.value)}
            />
          )}
        </Field>
        <Field
          id={id("gstin")}
          text={{ label: "GSTIN", help: "Each state where you are registered has its own GSTIN." }}
          error={error("gstin")}
        >
          {(props) => (
            <Input
              {...props}
              inputSize="lg"
              autoComplete="off"
              spellCheck={false}
              value={row.gstin}
              onChange={(e) => store.setPremises(row.key, "gstin", e.target.value)}
            />
          )}
        </Field>
        <Field id={id("state")} text={{ label: "State" }} error={error("state")}>
          {(props) => (
            <Choice
              field={props}
              label="State"
              value={row.state}
              options={[
                { value: "", label: "Choose a state" },
                ...state.choices.states.map((s) => ({ value: s.code, label: s.name })),
              ]}
              onChange={(next) => store.setPremises(row.key, "state", next)}
            />
          )}
        </Field>
      </div>
    </fieldset>
  );
}

export default function CompanyDetailsTab({ store, state }: { store: DetailsStore; state: DetailsState }) {
  const action = useAction();
  const form = useRef<HTMLFormElement>(null);
  const addButton = useRef<HTMLDivElement>(null);
  const added = useRef<string | null>(null);
  const conflictBox = useRef<HTMLDivElement>(null);
  const dirty = isDirty(state);
  const offerUndo = useOfferUndo();
  const toast = useToast();

  // A refused save moves the focus to the first field that needs a correction.
  const seen = useRef(state.invalidCount);
  useEffect(() => {
    if (state.invalidCount === seen.current) return;
    seen.current = state.invalidCount;
    form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [state.invalidCount]);

  const { conflict } = state;
  useEffect(() => {
    if (conflict) conflictBox.current?.focus();
  }, [conflict]);

  if (state.phase === "failed" || !state.saved) {
    return (
      <div className="max-w-3xl">
        <UsageLoadError message={LOAD_FAILED} busy={state.reading} onRetry={() => void store.load()} />
      </div>
    );
  }

  const { saved, draft, choices } = state;
  const full = draft.premises.length >= choices.maxPremises;
  const premisesError = state.errors.premises;
  const save = () => void action.run({ write: store.save });
  /** The pressed button leaves with its act, so the form itself takes the focus. */
  const holdFocus = () => form.current?.focus({ preventScroll: true });
  const discard = async () => {
    try {
      const got = await store.discard();
      if (got === null) toast.show({ key: "company-details:discard", variant: "error", title: TYPED_ON });
      else {
        const title = got.reread ? "The form shows what is saved now" : "Discarded your changes";
        offerUndo("discard", title, "discarded your changes", got.step);
      }
    } catch {
      // The store holds the reason, and the mark beside Save draws it.
    }
  };

  return (
    <form
      ref={form}
      noValidate
      tabIndex={-1}
      className="flex max-w-3xl flex-col gap-4 rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring"
      onSubmit={(e) => {
        e.preventDefault();
        if (dirty && !conflict && !state.saving && !state.reading) save();
      }}
    >
      <p className="text-xs text-muted-foreground">
        Fill in these details once, and your quotes and proposals will use them. Each field is optional. Only admins can
        open this page.
      </p>

      <GroupCard
        title="Company"
        help="How your company appears at the top of a quote."
        group="company"
        state={state}
        store={store}
      />

      <section aria-labelledby="details-premises" className={CARD}>
        <h2 id="details-premises" className="text-sm font-semibold text-foreground">
          Premises
        </h2>
        <p className="mt-1 text-xs text-muted-foreground">
          Your factories, offices and warehouses. Add one row for each place that you send goods or bills from.
        </p>
        <div className="mt-4 flex flex-col gap-3">
          {draft.premises.map((row, i) => (
            <PremisesRow
              key={row.key}
              row={row}
              number={i + 1}
              state={state}
              store={store}
              nameRef={(el) => {
                if (el && added.current === row.key) {
                  added.current = null;
                  el.focus();
                }
              }}
              onRemove={() => {
                const name = row.name.trim() || `Premises ${i + 1}`;
                offerUndo(row.key, `Removed ${name}`, `removed ${name}`, store.removePremises(row.key));
                addButton.current?.querySelector("button")?.focus();
              }}
            />
          ))}
          {premisesError ? (
            <p role="alert" className="text-xs text-destructive">
              {premisesError}
            </p>
          ) : null}
          <div ref={addButton} className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              icon="Plus"
              disabled={full}
              onClick={() => {
                added.current = store.addPremises();
              }}
            >
              Add premises
            </Button>
            {full ? (
              <span className="text-xs text-muted-foreground">You can add up to {choices.maxPremises} premises.</span>
            ) : null}
          </div>
        </div>
      </section>

      <GroupCard
        title="Payment"
        help="Where customers pay you. These bank details will print on your quotes."
        group="payment"
        state={state}
        store={store}
      />
      <GroupCard
        title="Usual terms"
        help="Each new quote starts with these. You will be able to change them on one quote."
        group="defaults"
        state={state}
        store={store}
      />
      <TaxCard state={state} store={store} />
      <FormatCard state={state} store={store} />
      <GroupCard
        title="Number of a quote"
        help="A quote gets its number at the first download. All quotes of one deal share the number, and each has its version. A quote that has a number keeps it."
        group="numbers"
        state={state}
        store={store}
      />

      <div className={BAR}>
        {conflict ? (
          <div
            ref={conflictBox}
            tabIndex={-1}
            role="alert"
            className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3 outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <div className="flex items-start gap-2 text-xs text-foreground">
              <Icon name="AlertTriangle" size={14} className="mt-0.5 shrink-0 text-warning" />
              <div className="min-w-0 flex-1 break-words">
                <p className="font-semibold">Someone else changed these details</p>
                <p className="mt-1">
                  {conflict.current.updatedBy ?? "Another admin"} saved them
                  {conflict.current.updatedAt ? ` on ${when(conflict.current.updatedAt)}` : ""}. What you typed is still
                  here, and it is not saved.
                </p>
                {conflict.changed.length > 0 ? <p className="mt-1">They changed: {conflict.changed.join(", ")}.</p> : null}
                <p className="mt-1">If you keep what you typed, it replaces all the details that they saved.</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="button" size="sm" onClick={() => void action.run({ write: store.keepMine })}>
                Keep what I typed and save
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => {
                  offerUndo("theirs", "The form shows their version now", "used their version", store.takeTheirs());
                  holdFocus();
                }}
              >
                Use their version
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Button type="submit" disabled={!dirty || state.saving || state.reading}>
              Save details
            </Button>
            {dirty ? (
              <Button
                type="button"
                variant="ghost"
                disabled={state.saving}
                loading={state.reading}
                onClick={() => {
                  void discard();
                  holdFocus();
                }}
              >
                Discard changes
              </Button>
            ) : null}
            <SaveMark action={markOf(state, action, save, () => void discard())} className="w-auto min-w-0" />
            <span className="ml-auto text-right text-xs text-muted-foreground">
              {dirty ? (
                <UnsavedMark label />
              ) : saved.updatedAt ? (
                `Last saved ${saved.updatedBy ? `by ${saved.updatedBy} ` : ""}on ${when(saved.updatedAt)}`
              ) : (
                "Nothing saved yet"
              )}
            </span>
          </div>
        )}
      </div>
    </form>
  );
}
