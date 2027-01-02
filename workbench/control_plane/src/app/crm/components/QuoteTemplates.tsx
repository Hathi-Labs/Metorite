"use client";

/**
 * The templates beside a quote (CRX 10j-5, task 7565, crm_complete.md §16 "The templates").
 *
 * Interaction: an admin opens a saved quote, presses "Save as a template", reads the words that go along and
 * gives it a name, or picks a template that it replaces. Later, a member opens a deal, presses "From a template"
 * and then the template, and lands in a new quote with the prices of today.
 *
 * ⚠️ The words of a note, a section or a term can name a customer, and a template carries them to the next one.
 * So the dialog shows each of them before the save.
 *
 * Fence: `recordQuotes.live.test.tsx`.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { SelectButton } from "@/components/ui/SelectButton";
import { useToast } from "@/components/ui/Toast";

import type { Quote } from "../lib/quotes";
import {
  CHECK_WORDS,
  daysOf,
  daysText,
  freeWords,
  makeTemplate,
  replaceTemplate,
  SAVE_AS,
  TEMPLATE_NAME_MAX,
  TEMPLATE_TAKES,
  templateLine,
  tried,
  useTemplates,
  type Template,
} from "../lib/quoteTemplates";

const LABEL = "text-[11px] text-muted-foreground";
const NEW = "";

/** The words of a template, each under its label. */
export function FreeWords({ words }: { words: { label: string; text: string }[] }) {
  return (
    <dl className="space-y-2 text-xs">
      {words.map((w, n) => (
        <div key={n} className="min-w-0">
          <dt className={LABEL}>{w.label}</dt>
          <dd className="whitespace-pre-line break-words text-foreground">{w.text}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The button of an admin on a stored quote. `onDirty`: the quote has unsaved changes. */
export function SaveTemplate({ quote, dirty, off, onDirty }: { quote: Quote; dirty: boolean; off: boolean; onDirty: () => void }) {
  const list = useTemplates();
  const [open, setOpen] = useState(false);
  /** A save runs. The dialog stays until the answer, so a refusal has its place. */
  const [busy, setBusy] = useState(false);
  if (!list.data?.can_edit) return null;
  return (
    <>
      <Button variant="ghost" size="sm" icon="BookmarkPlus" disabled={off} onClick={() => (dirty ? onDirty() : setOpen(true))}>
        {SAVE_AS}
      </Button>
      <Modal open={open} onClose={() => !busy && setOpen(false)} title={SAVE_AS} description={TEMPLATE_TAKES} size="xl">
        {open ? <SaveForm quote={quote} templates={list.data.templates} refresh={list.refresh} busy={busy} setBusy={setBusy} onDone={() => setOpen(false)} /> : null}
      </Modal>
    </>
  );
}

function SaveForm({ quote, templates, refresh, busy, setBusy, onDone }: {
  quote: Quote;
  templates: Template[];
  refresh: () => void;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [over, setOver] = useState(NEW);
  const [error, setError] = useState("");
  const old = templates.find((t) => t.id === over);
  const words = freeWords(quote);
  const save = async () => {
    if (busy || (!old && !name.trim())) return;
    setBusy(true);
    setError("");
    const failed = await tried(() => (old ? replaceTemplate(old, quote) : makeTemplate(name, quote)));
    refresh();
    setBusy(false);
    if (failed) return setError(failed);
    toast.show({ key: "crm-quote-template", variant: "success", title: `Template saved: ${old?.name ?? name.trim()}` });
    onDone();
  };
  return (
    <form
      className="flex min-h-0 flex-col gap-4 overflow-y-auto px-5 py-4"
      data-save-template=""
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      {templates.length > 0 ? (
        <SelectButton
          label="Save it as"
          nameHasValue
          value={over}
          options={[{ value: NEW, label: "A new template" }, ...templates.map((t) => ({ value: t.id, label: `In the place of ${t.name}` }))]}
          onChange={setOver}
          filterAbove={10}
          containFocus
          widthClass="w-full"
        />
      ) : null}
      {old ? (
        <p className="break-words text-xs text-foreground">
          This quote replaces all of <bdi className="font-medium">{old.name}</bdi>. The quotes that came from it stay as they are.
        </p>
      ) : (
        <div className="flex flex-col gap-1">
          <label htmlFor="quote-template-name" className={LABEL}>
            Name of the template
          </label>
          <Input id="quote-template-name" value={name} maxLength={TEMPLATE_NAME_MAX} autoComplete="off" placeholder="Such as: Printer with training" onChange={(e) => setName(e.target.value)} />
        </div>
      )}
      <div>
        <p className={LABEL}>Last day of a quote from it</p>
        <p className="text-xs text-foreground">{daysText(daysOf(quote))}</p>
      </div>
      {words.length > 0 ? (
        <div className="space-y-2 border-t border-border pt-3" data-template-words="">
          <p className="text-xs font-medium text-foreground">{CHECK_WORDS}</p>
          <FreeWords words={words} />
        </div>
      ) : null}
      <p role="alert" className={error ? "break-words text-xs text-destructive" : "sr-only"}>
        {error}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={!old && !name.trim()} aria-busy={busy || undefined}>
          {busy ? "Saving…" : old ? "Replace the template" : "Save the template"}
        </Button>
        <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** The templates that a member starts from. */
export function PickTemplate({ templates, disabled, onPick }: {
  templates: readonly Template[];
  disabled: boolean;
  /** *opener* has the focus again after the dialog closes. */
  onPick: (template: Template, opener: Element | null) => void;
}) {
  const [opener, setOpener] = useState<Element | null>(null);
  return (
    <>
      <Button variant="ghost" size="sm" icon="Files" disabled={disabled} onClick={(e) => setOpener(e.currentTarget)}>
        From a template
      </Button>
      <Modal open={opener !== null} onClose={() => setOpener(null)} title="Make a quote from a template" description="It gets the prices of today. You can change each line after that." size="md">
        <ul className="min-h-0 space-y-1 overflow-y-auto px-3 py-3" data-pick-template="">
          {templates.map((t) => (
            <li key={t.id}>
              <Button
                variant="ghost"
                size="none"
                layout="flex flex-col items-stretch"
                className="w-full gap-0.5 px-2 py-2 text-left"
                onClick={() => {
                  setOpener(null);
                  onPick(t, opener);
                }}
              >
                <span className="break-words text-xs font-medium text-foreground">
                  <bdi>{t.name}</bdi>
                </span>
                <span className="text-[11px] text-muted-foreground">{templateLine(t)}</span>
              </Button>
            </li>
          ))}
        </ul>
      </Modal>
    </>
  );
}
